"""Counting which open questions each scene comes back to, and the goal
promotion that reads the count. Before 2026-12-13 nothing wrote the count, so
the promotion never fired (and its save call would have raised if it had)."""

import json

from novel_agent.agent.loop_mentions import scene_mentions
from novel_agent.memory.entities import OpenLoop, Scene
from novel_agent.memory.manager import MemoryManager

# A fake embedding: one axis per topic word, so similarity is topic overlap.
TOPICS = ["notebook", "landing", "storm", "captain"]


def embed(texts):
    return [[1.0 if t in s.lower() else 0.0 for t in TOPICS] + [0.01] for s in texts]


def test_a_scene_about_the_question_mentions_it():
    older = [{"id": "OL0", "description": "What will the notebook reveal?"},
             {"id": "OL1", "description": "Will the storm break?"}]
    got = scene_mentions("She hides the notebook from the captain.", older, [], embed)
    assert got == {"OL0": "scene"}


def test_a_question_asked_again_counts_for_the_first():
    older = [{"id": "OL0", "description": "What will the notebook reveal?"}]
    new = [{"id": "OL5", "description": "What else is hidden in the notebook?"}]
    assert scene_mentions("The crew eats.", older, new, embed) == {"OL0": "restated"}


def test_nothing_to_compare_mentions_nothing():
    assert scene_mentions("anything", [], [], embed) == {}


class Cfg:
    def __init__(self, **kv):
        self.kv = kv

    def get(self, key, default=None):
        return self.kv.get(key, default)


def make_agent(tmp_path):
    from novel_agent.agent.agent import StoryAgent
    d = tmp_path / "n_1a2b3c4d"
    d.mkdir()
    (d / "state.json").write_text(json.dumps({"current_tick": 0}))
    a = StoryAgent.__new__(StoryAgent)
    a.memory = MemoryManager(d)
    a.config = Cfg()
    a.state = {"active_character": "C000", "story_goals": {"primary": None}}
    a._loop_mention_embed = embed
    return a


def test_five_scenes_on_one_question_promote_it_to_the_story_goal(tmp_path):
    a = make_agent(tmp_path)
    a.memory.save_open_loops([
        OpenLoop(id="OL0", description="What will the notebook reveal?",
                 related_characters=["C000"], created_in_scene="S000"),
        OpenLoop(id="OL1", description="Will the storm break?",
                 related_characters=["C000"], created_in_scene="S000")])
    for t in range(1, 6):
        a.memory.save_scene(Scene(id=f"S{t:03d}", tick=t,
                                  summary=["Livia studies the notebook again."]))
        assert a._record_loop_mentions(t, f"S{t:03d}") == {"OL0": "scene"}
    loops = {l.id: l for l in a.memory.load_open_loops()}
    assert loops["OL0"].scenes_mentioned == 5 and loops["OL0"].last_mentioned_tick == 5
    assert loops["OL1"].scenes_mentioned == 0

    result = a._check_goal_promotion(10)
    assert result is not None
    assert a.state["story_goals"]["primary"]["loop_id"] == "OL0"
    assert a.state["story_goals"]["primary"]["source"] == "auto_promoted"
    assert {l.id: l for l in a.memory.load_open_loops()}["OL0"].is_story_goal


def test_a_goal_the_author_set_is_never_replaced(tmp_path):
    a = make_agent(tmp_path)
    a.state["story_goals"]["primary"] = {"description": "x", "source": "user_specified"}
    assert a._check_goal_promotion(10) is None
    assert a.state["story_goals"]["primary"]["description"] == "x"


def test_the_count_can_be_switched_off(tmp_path):
    a = make_agent(tmp_path)
    a.config = Cfg(**{"coherence.loop_mentions": False})
    assert a._record_loop_mentions(1, "S001") is None
