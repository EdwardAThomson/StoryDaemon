"""Did the beat's planned event happen on the page? (agent/beat_event.py):
gauge only, fake judges, and the same-want count in agent/scene_change.py."""
import json
from types import SimpleNamespace

import pytest

from novel_agent.agent.agent import StoryAgent
from novel_agent.agent.beat_event import (confirm, happened, judge_beat_event,
                                          parse_answer)
from novel_agent.agent.scene_change import (MAYBE, same_stake, scene_change,
                                            stake_head, stake_runs)
from novel_agent.agent.scene_outcome import record_on_scene
from novel_agent.cli.commands.changes import display_changes, get_changes_info
from novel_agent.configs.config import Config
from novel_agent.memory.manager import MemoryManager
from novel_agent.memory.entities import Scene
from novel_agent.plot.entities import PlotBeat, PlotOutline
from novel_agent.plot.manager import PlotOutlineManager

SCENE = (
    "Before dawn the brig held the warmth of lamp-smoke. "
    "The captain spread the chart and said the boat would go at low water. "
    "They would reach the shelf at first light, if the tide allowed it."
)
LANDED = SCENE + " The boat grounded on the basalt shelf and the landing party stepped ashore."
EVENT = "The landing party reaches the basalt shelf at low water."


class FakeJudge:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []
        self.budgets = []

    def generate(self, prompt, max_tokens=None):
        self.prompts.append(prompt)
        self.budgets.append(max_tokens)
        return self.reply


def _reply(happened="yes", quote="The boat grounded on the basalt shelf and the landing party stepped ashore.",
           missing=""):
    return json.dumps({"happened": happened, "quote": quote, "missing": missing})


def test_parse_rejects_junk_and_unknown_answers():
    assert parse_answer(None) is None
    assert parse_answer("nothing") is None
    assert parse_answer(_reply(happened="maybe")) is None
    assert parse_answer(_reply(happened="No", quote="anything"))["quote"] == ""


def test_quote_is_checked_against_the_scene():
    assert confirm(parse_answer(_reply()), LANDED)["confirmed"] is True
    assert confirm(parse_answer(_reply()), SCENE)["confirmed"] is False
    assert confirm(parse_answer(_reply(happened="no")), SCENE)["confirmed"] is True


def test_happened_needs_a_confirmed_yes():
    assert happened(confirm(parse_answer(_reply()), LANDED))
    assert not happened(confirm(parse_answer(_reply()), SCENE))
    assert not happened(confirm(parse_answer(_reply(happened="partly")), LANDED))
    assert not happened(None)


def test_judge_budget_prompt_and_failures():
    judge = FakeJudge(_reply(happened="no", missing="they only plan the landing"))
    result = judge_beat_event(judge, SCENE, EVENT, Config())
    assert result == {"happened": "no", "quote": "", "missing": "they only plan the landing",
                      "confirmed": True}
    assert judge.budgets == [300 + 1000]
    assert EVENT in judge.prompts[0] and SCENE in judge.prompts[0]
    assert "Planning it, preparing for it" in judge.prompts[0]
    assert "If the event is itself an order, a plan" in judge.prompts[0]

    class Broken:
        def generate(self, prompt, max_tokens=None):
            raise RuntimeError("down")
    assert judge_beat_event(Broken(), SCENE, EVENT, Config()) is None
    assert judge_beat_event(FakeJudge("junk"), SCENE, EVENT, Config()) is None
    assert judge_beat_event(None, SCENE, EVENT, Config()) is None
    assert judge_beat_event(FakeJudge(_reply()), SCENE, "  ", Config()) is None


@pytest.fixture
def novel(tmp_path):
    memory = MemoryManager(tmp_path)
    PlotOutline(beats=[PlotBeat(id="PB009", description=EVENT, executed_in_scene="S010",
                                status="completed")]).to_json(tmp_path / "plot_outline.json")
    return tmp_path, memory


def _agent(project, memory, config, judge):
    return SimpleNamespace(config=config, llm=judge, memory=memory,
                           plot_manager=PlotOutlineManager(project, judge, config))


def test_agent_hook_off_by_default(novel):
    project, memory = novel
    judge = FakeJudge(_reply())
    beat = PlotBeat(id="PB009", description=EVENT)
    assert StoryAgent._check_beat_event(_agent(project, memory, Config(), judge), beat, LANDED) is None
    assert judge.prompts == []


def test_agent_hook_records_on_the_beat_and_scene_change_reads_it(novel):
    project, memory = novel
    config = Config()
    config.set("coherence.beat_event_check", True)
    beat = PlotBeat(id="PB009", description=EVENT)
    agent = _agent(project, memory, config, FakeJudge(_reply()))
    assert StoryAgent._check_beat_event(agent, beat, LANDED)["happened"] == "yes"
    stored = json.loads((project / "plot_outline.json").read_text())["beats"][0]
    assert stored["event_check"]["confirmed"] is True and stored["status"] == "completed"
    change = scene_change(project, "S010")
    # Shown beside the verdict, never counted in it.
    assert change["beat_event"] == "yes" and change["checked"] == []

    agent = _agent(project, memory, config, FakeJudge(_reply(happened="no")))
    StoryAgent._check_beat_event(agent, beat, SCENE)
    change = scene_change(project, "S010")
    assert change["beat_event"] == "no" and change["checked"] == []


def test_agent_hook_never_raises(novel):
    config = Config()
    config.set("coherence.beat_event_check", True)
    stub = SimpleNamespace(config=config, llm=FakeJudge(_reply()), plot_manager=None)
    assert StoryAgent._check_beat_event(stub, PlotBeat(id="PB009", description=EVENT), LANDED) is None


def test_old_outline_without_event_check_still_loads(novel):
    project, memory = novel
    data = json.loads((project / "plot_outline.json").read_text())
    data["beats"][0].pop("event_check", None)
    (project / "plot_outline.json").write_text(json.dumps(data))
    assert PlotOutlineManager(project, None, Config()).load_outline().beats[0].event_check == {}


# The thing at stake, named per scene by the outcome judge; repeats counted
# in Python.

def test_stake_head_and_same_stake_on_rehearsal_stakes():
    assert stake_head("the hidden notebook") == "notebook"
    assert stake_head("her brother\u2019s notebooks") == "notebook"
    assert stake_head("the map of the coast") == "map"
    assert stake_head("") == ""
    assert same_stake("the cipher notebook", "the notebook")
    assert not same_stake("the hidden notebook", "the hidden note")
    assert not same_stake("", "the notebook")


def test_stake_runs_count_scenes_in_a_row():
    stakes = ["the notebook", "the cipher notebook", None, "the notebook",
              "the basalt shelf", "the shelf"]
    assert stake_runs(stakes) == [1, 2, 0, 1, 1, 2]


def test_changes_command_shows_stakes_and_events(novel, capsys):
    project, memory = novel
    for i, stake in enumerate(["the notebook", "the hidden notebook"]):
        sid = f"S01{i}"
        memory.save_scene(Scene(id=sid, tick=10 + i, title=f"Scene {i}"))
        record_on_scene(memory, sid, {"want": "keep it", "stake": stake, "outcome": "part",
                                      "outcome_confirmed": True,
                                      "reveal": "", "reveal_confirmed": False})
    data = json.loads((project / "plot_outline.json").read_text())
    data["beats"][0]["event_check"] = {"happened": "no", "confirmed": True}
    (project / "plot_outline.json").write_text(json.dumps(data))
    info = get_changes_info(project)
    assert info["longest_stake_run"] == 2 and info["beat_events"] == {"no": 1}
    assert info["stakes"] == {"notebook": 2}
    assert [r["verdict"] for r in info["scenes"]] == [MAYBE, MAYBE]
    display_changes(info, verbose=True)
    out = capsys.readouterr().out
    assert "(same stake x2)" in out and "event: no" in out and "at stake: the notebook" in out
    assert "Longest run of scenes about the same thing: 2" in out
    assert "Most often at stake: notebook, in 2 of 2 scenes" in out
    assert "Beat events on the page (judged): 1 no" in out
