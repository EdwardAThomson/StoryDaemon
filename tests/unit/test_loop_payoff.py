"""Payoff pressure tests (loop-aging Slice L2b, coherence.loop_payoff).

The gauge (Slice L1) found that nothing ever pushed the story back to an old
open question: the planner was shown five loops picked by word overlap with the
scene it had just decided to write, so the oldest were the least likely to
appear. With coherence.loop_payoff on, the oldest overdue ARC question is put in
front of all three planner stages and the writer, and the one-question judge
decides afterwards whether the scene answered it. Off (the default), nothing
changes.
"""

import json
import tempfile
from pathlib import Path

import pytest

from novel_agent.agent.agent import StoryAgent
from novel_agent.agent.loop_aging import (
    payoff_asks_for_answer,
    payoff_candidates,
    payoff_planner_section,
    payoff_writer_lines,
)
from novel_agent.agent.multi_stage_planner import MultiStagePlanner
from novel_agent.agent.writer_context import WriterContextBuilder
from novel_agent.configs.config import Config
from novel_agent.memory.entities import OpenLoop
from novel_agent.memory.manager import MemoryManager


def _loop(loop_id, description, **kwargs):
    return OpenLoop(id=loop_id, description=description, **kwargs)


def _config(**overrides):
    config = Config()
    config.config.setdefault("coherence", {}).update(overrides)
    return config


def _ledger():
    return [
        _loop("OL0", "Who sealed the compartment from the outside?", created_tick=1,
              importance="high"),
        _loop("OL1", "Will she reach the airlock before it cycles, or not?", created_tick=0),
        _loop("OL2", "What is the full scope of the conspiracy?", created_tick=0),
        _loop("OL3", "Why was the reactor log wiped?", created_tick=8),
        _loop("OL4", "What did the captain hide in the manifest?", created_tick=1,
              importance="critical"),
        _loop("OL5", "Answered already.", created_tick=0, status="resolved"),
    ]


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------

def test_off_by_default_pushes_nothing():
    assert payoff_candidates(_ledger(), 10, Config()) == []


def test_pushes_the_oldest_overdue_arc_question_only():
    config = _config(loop_payoff=True, target_story_length=16)  # threshold 5
    picked = payoff_candidates(_ledger(), 10, config)
    # OL1 is older but scene-local suspense, OL2 restates the throughline, OL5
    # is closed: none of them is debt. OL0 and OL4 tie on age; importance breaks it.
    assert [l.id for l in picked] == ["OL4"]


def test_limit_and_young_loops():
    config = _config(loop_payoff=True, target_story_length=16, loop_payoff_max=3)
    picked = payoff_candidates(_ledger(), 10, config)
    assert [l.id for l in picked] == ["OL4", "OL0"]  # OL3 (age 2) is not overdue


def test_nothing_overdue_early_in_the_story():
    config = _config(loop_payoff=True, target_story_length=16)
    assert payoff_candidates(_ledger(), 3, config) == []


def test_ask_depends_on_arc_phase():
    loop = [_ledger()[0]]
    assert not payoff_asks_for_answer("rising")
    assert payoff_asks_for_answer("peak")
    assert payoff_asks_for_answer("resolution")
    early = payoff_planner_section(loop, 10, "rising")
    late = payoff_planner_section(loop, 10, "falling")
    assert "Who sealed the compartment" in early and "open 9 scenes" in early
    assert "real, concrete part of the answer" in early
    assert "ANSWERS this question" in late and "part of the answer" not in late
    assert payoff_planner_section([], 10, "peak") == ""
    assert payoff_writer_lines([], "peak") == []
    assert "takes up" in payoff_writer_lines(loop, "rising")[0]
    assert "answers" in payoff_writer_lines(loop, "peak")[0]


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------

class FakeMemory:
    def __init__(self, loops):
        self._loops = loops

    def load_open_loops(self):
        return list(self._loops)

    def load_all_lore(self):
        return []

    def load_character(self, char_id):
        return None

    def get_character_relationships(self, char_id):
        return []


class FakeSearch:
    def search_scenes(self, query, limit=3):
        return []


def _planner(loops, config):
    planner = MultiStagePlanner.__new__(MultiStagePlanner)
    planner.memory = FakeMemory(loops)
    planner.vector = FakeSearch()
    planner.config = config
    planner.stage_stats = {"loop_ids_shown": []}
    return planner


def test_stage2_always_shows_the_pushed_question_first():
    config = _config(loop_payoff=True, target_story_length=16)
    planner = _planner(_ledger(), config)
    planner._payoff = planner._payoff_loops({"current_tick": 10})
    context = planner._gather_relevant_context("the reactor log was wiped", {})
    shown = planner.stage_stats["loop_ids_shown"]
    assert shown[0] == "OL4"  # no word overlap with the intention, still shown
    assert len(shown) <= 5


def test_strategic_section_present_only_when_pushing():
    config = _config(loop_payoff=True, target_story_length=16)
    planner = _planner(_ledger(), config)
    assert planner._payoff_section({"current_tick": 10}) == ""
    planner._payoff = planner._payoff_loops({"current_tick": 10})
    section = planner._payoff_section({"current_tick": 10})
    assert "## Overdue Open Question" in section
    assert "What did the captain hide in the manifest?" in section


def test_off_leaves_stage2_selection_unchanged():
    planner = _planner(_ledger(), Config())
    planner._payoff = planner._payoff_loops({"current_tick": 10})
    assert planner._payoff == []
    context = planner._gather_relevant_context("the reactor log was wiped", {})
    assert context["relevant_loops"][0].id == "OL3"


# ---------------------------------------------------------------------------
# Writer and judge
# ---------------------------------------------------------------------------

@pytest.fixture
def memory():
    with tempfile.TemporaryDirectory() as tmpdir:
        m = MemoryManager(Path(tmpdir))
        m.save_open_loops(_ledger())
        yield m


def test_writer_canon_names_the_pushed_question(memory):
    builder = WriterContextBuilder.__new__(WriterContextBuilder)
    builder.memory = memory
    builder.config = Config()
    loops = builder._payoff_loops({"payoff_loops": ["OL4", "OL5", "OL99"]})
    # Closed and unknown ids are dropped.
    assert [l.id for l in loops] == ["OL4"]
    assert builder._payoff_loops({}) == []


class FakeJudgeLLM:
    def __init__(self, verdict):
        self.verdict = verdict
        self.calls = 0

    def generate(self, prompt, max_tokens=None):
        self.calls += 1
        return json.dumps({"resolved": self.verdict, "reason": "the manifest is read aloud"})


def _agent(memory, llm, **overrides):
    agent = StoryAgent.__new__(StoryAgent)
    agent.memory = memory
    agent.llm = llm
    agent.config = _config(**overrides)
    return agent


def test_judge_closes_an_answered_push(memory):
    llm = FakeJudgeLLM(True)
    agent = _agent(memory, llm, loop_payoff=True)
    result = agent._judge_payoff_loops({"payoff_loops": ["OL4"]}, "S010", "scene text")
    assert result["closed"] == ["OL4"] and llm.calls == 1
    closed = {l.id: l for l in memory.load_open_loops()}["OL4"]
    assert closed.status == "resolved" and closed.resolved_in_scene == "S010"


def test_judge_leaves_an_unanswered_push_open(memory):
    agent = _agent(memory, FakeJudgeLLM(False), loop_payoff=True)
    result = agent._judge_payoff_loops({"payoff_loops": ["OL4"]}, "S010", "scene text")
    assert result["closed"] == [] and result["refused"][0]["loop"] == "OL4"
    assert {l.id: l for l in memory.load_open_loops()}["OL4"].status == "open"


def test_judge_does_nothing_when_off_or_not_pushed(memory):
    llm = FakeJudgeLLM(True)
    assert _agent(memory, llm)._judge_payoff_loops({"payoff_loops": ["OL4"]}, "S010", "x") is None
    assert _agent(memory, llm, loop_payoff=True)._judge_payoff_loops({}, "S010", "x") is None
    assert llm.calls == 0


def test_judge_counts_an_extractor_closure_this_scene(memory):
    memory.resolve_open_loop(loop_id="OL4", scene_id="S010", summary="extractor")
    llm = FakeJudgeLLM(True)
    agent = _agent(memory, llm, loop_payoff=True)
    result = agent._judge_payoff_loops({"payoff_loops": ["OL4"]}, "S010", "x")
    assert result["already_closed"] == ["OL4"] and llm.calls == 0


def test_two_questions_and_variety_line():
    loops = _ledger()[:1] + _ledger()[4:5]
    section = payoff_planner_section(loops, 10, "rising")
    assert "## Overdue Open Questions" in section
    assert "at least one of these questions" in section
    assert "Answer both if the scene allows it." in section
    assert "not only through a character explaining" in section
    single = payoff_planner_section(loops[:1], 10, "rising")
    assert "Answer both" not in single and "not only through" in single
    head = payoff_writer_lines(loops, "peak")[0]
    assert head.startswith("**Long-open questions") and "at least one" in head
