"""The cache-friendly layout of a section request (generation.subblock_cache_layout).

What repeats across a scene's section calls comes first and is marked with
llm-backends' CACHE_BREAK; each call's own slice comes last. The check that
matters is that consecutive calls share their marked prefix piece for piece,
since that is what a provider can reuse. Fake LLM only.
"""
import pytest

from novel_agent.agent import prompts as P
from novel_agent.agent.prompts import format_scene_section_prompt
from novel_agent.agent.scene_skeleton import plan_rules, skeleton_lines
from novel_agent.agent.writer import SceneWriter

from test_sectioned_writing import Cfg, FakeLLM, _ctx

BRK = ""
SK = ["SETTING"] + ["DIALOGUE"] * 7
PER_ITEM = {"generation.subblock_generation": True,
            "generation.subblock_section_blocks": 1,
            "generation.subblock_section_jobs": False}


@pytest.fixture(autouse=True)
def marker(monkeypatch):
    # The test venv may carry an llm-backends older than 0.3.0; pin the marker.
    monkeypatch.setattr(P, "_cache_break", lambda: BRK)


def _write(cfg, skeleton=SK, ctx=None):
    llm = FakeLLM([f"[{i}] Paragraph {i}." for i in range(1, len(skeleton) + 1)])
    scene = SceneWriter(llm, Cfg(**cfg)).write_scene(ctx or _ctx(skeleton))
    return llm, scene


def test_consecutive_calls_share_their_marked_prefix():
    llm, scene = _write(PER_ITEM)
    assert scene["sectioned"] and len(llm.prompts) == len(SK)
    for a, b in zip(llm.prompts, llm.prompts[1:]):
        pa, pb = a.split(BRK), b.split(BRK)
        # Every piece before a call's own tail reappears, unchanged and in
        # place, at the start of the next call.
        assert pb[:len(pa) - 1] == pa[:-1]
        assert len(pb) == len(pa) + 1        # one more paragraph so far


def test_the_brief_comes_before_the_prose_and_the_slice_after():
    llm, _ = _write(PER_ITEM)
    p = llm.prompts[3]
    brief = p.index("Mira confronts the archivist")
    prose = p.index("Paragraph 3.")
    own = p.index("## Your Section: paragraphs 4 to 4")
    assert brief < prose < own
    assert "## The Whole Paragraph Plan" in p.split(BRK)[0]


def test_old_layout_is_untouched_when_off():
    llm, _ = _write({**PER_ITEM, "generation.subblock_cache_layout": False})
    assert all(BRK not in p for p in llm.prompts)
    assert "The Scene So Far (complete text, paragraphs 1 to 3)" in llm.prompts[3]
    assert "## The Whole Paragraph Plan" not in llm.prompts[3]


def test_old_layout_matches_the_old_prompt_byte_for_byte():
    kw = dict(plan_lines=skeleton_lines(SK, 3, 4),
              first=3, last=4, scene_so_far="[1] A.\n\n[2] B.")
    rules = plan_rules(sectioned=True)
    before = format_scene_section_prompt(_ctx(SK), plan_rules=rules + "\nSTYLE", **kw)
    after = format_scene_section_prompt(_ctx(SK), plan_rules=rules,
                                        section_rules="\nSTYLE", **kw)
    assert before == after


def test_per_section_rules_stay_out_of_the_cached_prefix():
    p = format_scene_section_prompt(
        _ctx(SK), plan_lines=skeleton_lines(SK, 3, 3), plan_rules="RULES",
        first=3, last=3, scene_so_far="[1] A.\n\n[2] B.",
        section_rules="## Style for this section: 40 words", cache_layout=True)
    *cached, tail = p.split(BRK)
    assert "RULES" in cached[0]
    assert "Style for this section" in tail
    assert not any("Style for this section" in c for c in cached)


def test_a_hidden_ending_never_sees_the_whole_plan():
    kw = dict(plan_lines="2. DIALOGUE", plan_rules="R", first=2, last=2,
              scene_so_far="[1] A.", cache_layout=True,
              whole_plan="1. SETTING\n2. DIALOGUE\n3. the ledger is handed over")
    hidden = format_scene_section_prompt(_ctx(SK), section_job="Mira arrives.",
                                         hide_ending=True, **kw)
    shown = format_scene_section_prompt(_ctx(SK), section_job="Mira arrives.",
                                        hide_ending=True, is_last=True, **kw)
    assert "ledger is handed over" not in hidden
    assert "ledger is handed over" in shown


def test_no_marker_without_the_new_package(monkeypatch):
    monkeypatch.setattr(P, "_cache_break", lambda: "")
    llm, _ = _write(PER_ITEM)
    assert all(BRK not in p for p in llm.prompts)
    # The order still puts the repeated text first, for providers that
    # cache a repeated prefix on their own.
    assert llm.prompts[4].index("Paragraph 4.") < llm.prompts[4].index("## Your Section")
