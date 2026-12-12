"""The prose is held to the records before the scene is saved.

The writer was told to name only the cast, and nothing held it to that: "Mr.
Harker", walk-ons Opus named itself, Valmouth. Ed chose on 2026-12-11: a name
with no record gets one targeted repair, and a name still there fails the tick
with nothing saved."""
import shutil
import tempfile
from pathlib import Path

import pytest

from novel_agent.agent import prose_names as pn
from novel_agent.agent.agent import StoryAgent
from novel_agent.configs.config import Config
from novel_agent.memory.entities import Character, Location
from novel_agent.memory.manager import MemoryManager


SCENE = (
    "Theobald climbed to the quarterdeck at first light.\n\n"
    "\"The soundings are wrong,\" said Harker, handing her the log.\n\n"
    "She read it twice. Harker waited by the rail, and Harker said nothing.\n\n"
    "By noon they were bound for Valmouth Harbour, where the charts were kept."
)


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def generate(self, prompt, max_tokens=None):
        self.prompts.append((prompt, max_tokens))
        return self.reply(prompt) if callable(self.reply) else self.reply


@pytest.fixture
def agent():
    d = Path(tempfile.mkdtemp())
    (d / "state.json").write_text("{}")
    memory = MemoryManager(d)
    memory.save_character(Character(id=memory.generate_id("character"), first_name="Theobald",
                                    family_name="Thornbury", gender="female", role="protagonist"))
    memory.save_location(Location(id=memory.generate_id("location"), name="Graywater Point"))
    a = StoryAgent.__new__(StoryAgent)
    a.memory = memory
    a.config = Config()
    a.state = {"story_foundation": {"premise": "A survey brig, the Alcyone, charts islands.",
                                    "setting": "a survey brig"}}
    yield a
    shutil.rmtree(d, ignore_errors=True)


def test_paragraphs_split_and_join_byte_for_byte():
    text = "One.\n\n  Two.\n \n\nThree."
    paras, seps = pn.split_paragraphs(text)
    assert paras == ["One.", "Two.", "Three."]
    assert pn.join_paragraphs(paras, seps) == text


def test_only_paragraphs_naming_a_stray_are_sent():
    paras, _ = pn.split_paragraphs(SCENE)
    assert pn.paragraphs_naming(paras, ["Harker", "Valmouth Harbour"]) == [2, 3, 4]
    assert pn.paragraphs_naming(paras, ["Hark"]) == []  # whole words only


def test_a_repair_of_the_wrong_size_is_refused():
    paras = ["Harker said nothing at all to anyone there, not to the master, not to the boy, "
             "not even to the cook who fed him."]
    out, applied, refused = pn.apply_repair(paras, [1], "[1] The clerk said nothing.")
    assert applied == [] and refused == [1] and out == paras
    out, applied, refused = pn.apply_repair(paras, [1], "[1] The clerk said nothing at all to anyone there, not to the master, "
                                           "not to the boy, not even to the cook who fed him.")
    assert applied == [1] and out[0].startswith("The clerk")


def test_a_scene_with_only_recorded_names_is_untouched(agent):
    agent.llm = FakeLLM("should not be called")
    scene = {"text": "Theobald walked to Graywater Point and back."}
    report = agent._hold_prose_names(scene)
    assert report["found"] == {"people": [], "places": []}
    assert agent.llm.prompts == []
    assert scene["text"] == "Theobald walked to Graywater Point and back."


def test_stray_names_are_repaired_and_only_their_paragraphs_change(agent):
    def reply(prompt):
        assert "Harker" in prompt and "Valmouth Harbour" in prompt
        assert "Theobald Thornbury" in prompt and "Graywater Point" in prompt
        assert "[1]" not in prompt  # the clean paragraph is not sent
        return ("[2] \"The soundings are wrong,\" said the master, handing her the log.\n\n"
                "[3] She read it twice. The master waited by the rail, and the master said nothing.\n\n"
                "[4] By noon they were bound for Graywater Point, where the charts were kept.")
    agent.llm = FakeLLM(reply)
    scene = {"text": SCENE}
    report = agent._hold_prose_names(scene)
    assert report["found"]["people"] == ["Harker"]
    assert report["found"]["places"] == ["Valmouth Harbour"]
    assert report["repaired"] == [2, 3, 4]
    assert "Harker" not in scene["text"] and "Valmouth" not in scene["text"]
    assert scene["text"].split("\n\n")[0] == SCENE.split("\n\n")[0]
    assert scene["name_hold"] is report


def test_a_name_left_after_the_repair_fails_the_tick_and_keeps_the_text(agent):
    agent.llm = FakeLLM(lambda prompt: "\n\n".join(
        f"[{i}] {p}" for i, p in enumerate(SCENE.split("\n\n"), 1) if i > 1))
    scene = {"text": SCENE}
    with pytest.raises(ValueError, match="Harker"):
        agent._hold_prose_names(scene)
    assert scene["text"] == SCENE


def test_a_failed_repair_call_fails_the_tick(agent):
    def boom(prompt):
        raise RuntimeError("backend down")
    agent.llm = FakeLLM(boom)
    with pytest.raises(ValueError, match="nothing was saved"):
        agent._hold_prose_names({"text": SCENE})


def test_the_hold_can_be_switched_off(agent):
    agent.config.set("coherence.prose_name_hold", False)
    agent.llm = FakeLLM("should not be called")
    scene = {"text": SCENE}
    assert agent._hold_prose_names(scene) is None
    assert scene["text"] == SCENE


def test_a_nickname_or_a_name_the_record_claimed_counts_as_recorded(agent):
    c = agent.memory.load_character(agent.memory.list_characters()[0])
    c.nicknames = ["Theo"]
    agent.memory.save_character(c)
    agent.llm = FakeLLM("should not be called")
    scene = {"text": "Theo laughed. Theo always laughed, and Theo meant it."}
    assert agent._hold_prose_names(scene)["found"]["people"] == []


def test_repair_finds_an_accented_name_in_its_paragraph():
    from novel_agent.agent.prose_names import paragraphs_naming
    paras = ["She stood at the rail.", "A widow in Valparaíso wrote to him."]
    assert paragraphs_naming(paras, ["Valparaíso"]) == [2]
