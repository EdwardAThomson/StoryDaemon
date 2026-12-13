"""The judged scene outcome (agent/scene_outcome.py): gauge only, fake judges."""
import json
from types import SimpleNamespace

import pytest

from novel_agent.agent.agent import StoryAgent
from novel_agent.agent.scene_change import MAYBE, MOVED, STILL, scene_change
from novel_agent.agent.scene_outcome import (confirm, judge_scene_outcome,
                                             parse_answer, record_on_scene)
from novel_agent.cli.commands.changes import display_changes, get_changes_info
from novel_agent.configs.config import Config
from novel_agent.memory.entities import Character, Scene
from novel_agent.memory.manager import MemoryManager

SCENE = (
    "The quartermaster laid the ledger on the table. "
    "\"You signed for the second crate,\" she said. "
    "The steward looked at the page and his face went grey. "
    "He admitted it at last: he had sold the crate at the last port."
)


class FakeJudge:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []
        self.budgets = []

    def generate(self, prompt, max_tokens=None):
        self.prompts.append(prompt)
        self.budgets.append(max_tokens)
        return self.reply


def _reply(**kw):
    base = {"want": "make the steward confess", "outcome": "got",
            "outcome_quote": "He admitted it at last: he had sold the crate at the last port.",
            "reveal": "The steward sold the crate at the last port.",
            "reveal_quote": "he had sold the crate at the last port",
            "stake": "the second crate"}
    base.update(kw)
    return json.dumps(base)


def test_parse_rejects_unknown_outcome_and_junk():
    assert parse_answer(None) is None
    assert parse_answer("no json here") is None
    assert parse_answer(_reply(outcome="won")) is None
    answer = parse_answer("Sure:\n" + _reply(reveal="none", reveal_quote="x"))
    assert answer["outcome"] == "got" and answer["reveal"] == "" and answer["reveal_quote"] == ""


def test_no_attempt_drops_its_quote():
    answer = parse_answer(_reply(outcome="no_attempt", outcome_quote="anything"))
    assert answer["outcome_quote"] == ""
    assert confirm(answer, SCENE)["outcome_confirmed"] is False


def test_quotes_are_checked_against_the_scene():
    good = confirm(parse_answer(_reply()), SCENE)
    assert good["outcome_confirmed"] and good["reveal_confirmed"]
    bad = confirm(parse_answer(_reply(outcome_quote="She slammed the door and left the ship.")), SCENE)
    assert bad["outcome_confirmed"] is False and bad["reveal_confirmed"] is True


def test_judge_uses_answer_budget_plus_thinking_room_and_hides_nothing_but_the_plan():
    judge = FakeJudge(_reply())
    result = judge_scene_outcome(judge, SCENE, "Ada Hale", Config())
    assert result["outcome"] == "got" and result["outcome_confirmed"] and result["pov"] == "Ada Hale"
    assert judge.budgets == [300 + 1000]
    assert "Ada Hale" in judge.prompts[0] and SCENE in judge.prompts[0]
    assert result["stake"] == "the second crate" and "4. STAKE" in judge.prompts[0]


def test_judge_never_raises():
    class Broken:
        def generate(self, prompt, max_tokens=None):
            raise RuntimeError("backend down")
    assert judge_scene_outcome(Broken(), SCENE, "Ada", Config()) is None
    assert judge_scene_outcome(FakeJudge("garbage"), SCENE, "Ada", Config()) is None
    assert judge_scene_outcome(None, SCENE, "Ada", Config()) is None
    assert judge_scene_outcome(FakeJudge(_reply()), "  ", "Ada", Config()) is None


@pytest.fixture
def novel(tmp_path):
    memory = MemoryManager(tmp_path)
    memory.save_character(Character(id="C000", first_name="Ada", family_name="Hale",
                                    gender="female", age_group="adult"))
    memory.save_scene(Scene(id="S001", tick=1, title="The Ledger", pov_character_id="C000"))
    return tmp_path, memory


def test_confirmed_outcome_moves_the_scene(novel):
    project, memory = novel
    assert scene_change(project, "S001")["verdict"] == STILL
    result = judge_scene_outcome(FakeJudge(_reply()), SCENE, "Ada Hale", Config())
    assert record_on_scene(memory, "S001", result)
    change = scene_change(project, "S001")
    assert change["verdict"] == MOVED and change["outcome"] == "got"
    assert [c["kind"] for c in change["checked"]] == ["outcome_got"]
    assert [c["kind"] for c in change["claimed"]] == ["reveal"]


def test_part_or_reveal_alone_is_only_maybe(novel):
    """In the 2026-12-12 rehearsal every scene had a part or a reveal, so
    counting them as checked made all 12 scenes "moved"."""
    project, memory = novel
    record_on_scene(memory, "S001", judge_scene_outcome(
        FakeJudge(_reply(outcome="part")), SCENE, "Ada Hale", Config()))
    change = scene_change(project, "S001")
    assert change["verdict"] == MAYBE and change["checked"] == []
    assert [c["kind"] for c in change["claimed"]] == ["outcome_part", "reveal"]


def test_unconfirmed_or_no_attempt_adds_nothing(novel):
    project, memory = novel
    bad = judge_scene_outcome(FakeJudge(_reply(outcome_quote="Not in the scene at all, truly.",
                                               reveal="none")), SCENE, "Ada Hale", Config())
    record_on_scene(memory, "S001", bad)
    change = scene_change(project, "S001")
    assert change["verdict"] == STILL and change["outcome"] == "got"
    none = judge_scene_outcome(FakeJudge(_reply(outcome="no_attempt", reveal="none")),
                               SCENE, "Ada Hale", Config())
    record_on_scene(memory, "S001", none)
    assert scene_change(project, "S001")["verdict"] == STILL


def test_changes_command_shows_endings(novel, capsys):
    project, memory = novel
    record_on_scene(memory, "S001", judge_scene_outcome(
        FakeJudge(_reply(outcome="part")), SCENE, "Ada Hale", Config()))
    info = get_changes_info(project)
    assert info["endings"] == {"part": 1}
    display_changes(info)
    out = capsys.readouterr().out
    assert "ending: part" in out and "Scene endings (judged): 1 part" in out


def _agent_stub(memory, config, judge):
    return SimpleNamespace(memory=memory, config=config, llm=judge)


def test_agent_hook_is_off_by_default(novel):
    _, memory = novel
    judge = FakeJudge(_reply())
    assert StoryAgent._judge_scene_outcome(_agent_stub(memory, Config(), judge), "S001", SCENE) is None
    assert judge.prompts == []
    assert "outcome" not in (memory.load_scene("S001").metadata or {})


def test_agent_hook_records_when_on(novel):
    _, memory = novel
    config = Config()
    config.set("coherence.scene_outcome", True)
    judge = FakeJudge(_reply(outcome="lost"))
    result = StoryAgent._judge_scene_outcome(_agent_stub(memory, config, judge), "S001", SCENE)
    assert result["outcome"] == "lost"
    assert "The main character is Ada Hale." in judge.prompts[0]
    assert memory.load_scene("S001").metadata["outcome"]["outcome"] == "lost"


def test_agent_hook_never_raises(novel):
    _, memory = novel
    config = Config()
    config.set("coherence.scene_outcome", True)
    stub = SimpleNamespace(memory=None, config=config, llm=FakeJudge(_reply()))
    assert StoryAgent._judge_scene_outcome(stub, "S001", SCENE) is None
