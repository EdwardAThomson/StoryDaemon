"""Story programs (novel_agent/story_program): reading, checking and running.

Fakes only: no API calls. Characters are written by id and named in the fake
records only, as the name generator would mint them.
"""
import pytest

from novel_agent.story_program import (Entity, ProgramError, SceneBrief,
                                       compile_program, run_scene, step_prompt)
from novel_agent.story_program.run import StoryProgramRunError

ROSTER = {
    "C000": Entity("C000", "character", "Petronilla Carpenter", last_scene=3),
    "C001": Entity("C001", "character", "William Somerville", last_scene=3),
    "C002": Entity("C002", "character", "Rowland Bosworth", status="dead"),
    "C003": Entity("C003", "character", "Agnes Tavistock"),
    "L003": Entity("L003", "location", "the harbour office"),
    "L004": Entity("L004", "location", "the old granary", status="destroyed"),
}

GOOD = '''
cast = [C000, C001]
before = context(4) + facts(scenes[3]) + canon([C000, C001, L003])

plan = [
    paragraph("action", C000, "arrives at the office after closing and finds the door unlocked"),
    paragraph("thoughts", C000, "weighs whether he expected her"),
    dialog(C001, C000, "make her leave without asking about the ledger"),
    dialog(C000, C001, "ask about the ledger without saying what she knows"),
    dialog(C001, C000, "deflect with a half-truth"),
    paragraph("action", C000, "sees the ledger on the shelf, a page torn out"),
    paragraph("thoughts", C000, "realises he is protecting someone", sees=ENDING),
]

scenes[4] = scene(plan, L003, before, cast)
'''

TARGETS = {4: {"ACTION": 2, "INTERIORITY": 2, "DIALOGUE": 3}}


def compile_good(**kw):
    kw.setdefault("known_scenes", [0, 1, 2, 3])
    return compile_program(GOOD, ROSTER, **kw)


def problems_of(source, **kw):
    with pytest.raises(ProgramError) as e:
        compile_program(source, ROSTER, **kw)
    return e.value.problems


def scene_with(steps, cast="[C000, C001]", setting="L003", ctx="context(4)"):
    return f"scenes[4] = scene([{steps}], {setting}, {ctx}, {cast})\n"


# ---------------------------------------------------------------- reading

def test_good_program_compiles_to_steps():
    prog = compile_good(targets=TARGETS)
    assert [s.number for s in prog.scenes] == [4]
    sc = prog.scenes[0]
    assert sc.setting == "L003" and sc.cast == ["C000", "C001"]
    assert [r.what for r in sc.context] == ["context", "facts", "canon"]
    assert [s.kind for s in sc.steps] == ["ACTION", "INTERIORITY", "DIALOGUE",
                                          "DIALOGUE", "DIALOGUE", "ACTION",
                                          "INTERIORITY"]
    assert sc.steps[2].who == "C001" and sc.steps[2].listener == "C000"
    assert [s.ending for s in sc.steps] == [False] * 6 + [True]
    assert prog.warnings == []
    d = prog.to_dict()
    assert d["scenes"][0]["steps"][0]["text"].startswith("arrives")


def test_program_is_never_executed():
    # a program that would have a side effect if run as Python is refused
    # before anything is built
    src = '__import__("os").system("echo hi")\n' + scene_with('paragraph("action", C000, "x")')
    probs = problems_of(src)
    assert any("dots are not allowed" in p for p in probs)


@pytest.mark.parametrize("src, expect", [
    ("import os\n", "imports are not allowed"),
    ("x = open('f')\n", "only the story functions"),
    ("x = C000.name\n", "dots are not allowed"),
    ("for i in [1]:\n    x = i\n", "loops are not allowed"),
    ("x = lambda: 1\n", "new functions cannot be defined"),
    ("x = 1 - 2\n", "only + is allowed"),
    ("_x = 1\n", "names starting with _"),
    ("x = [c for c in [C000]]\n", "loops are not allowed"),
    ("def f():\n    pass\n", "new functions cannot be defined"),
])
def test_non_story_code_is_refused(src, expect):
    assert any(expect in p for p in problems_of(src))


def test_unreadable_and_empty_programs():
    assert problems_of("scenes[4] = scene(") [0].startswith("line 1: the program cannot be read")
    assert problems_of("   ") == ["the program is empty"]
    assert "writes no scene" in problems_of("cast = [C000]\n")[0]


@pytest.mark.parametrize("src, expect", [
    ("paragraph = 1\n", "story word"),
    ("C005 = 1\n", "looks like a record id"),
    ("x = scene([paragraph('action', C000, 'x')], L003, context(4), [C000])\n",
     "must be assigned to scenes[n]"),
    ("scenes[4] = 3\n", "must be given a scene"),
    ("x = paragraph('dialogue', C000, 'x')\n", "write speech with dialog"),
    ("x = paragraph('musing', C000, 'x')\n", "unknown paragraph kind"),
    ("x = paragraph('action', 'C000', 'x')\n", "record id written bare"),
    ("x = paragraph('action', C000, '')\n", "text in quotes"),
    ("x = paragraph('action', C000, 'x', mood='sad')\n", "has no 'mood'"),
    ("x = paragraph('action', C000)\n", "needs what"),
    ("x = paragraph('action', C000, 'x', length='huge')\n", "length must be"),
    ("x = paragraph('action', C000, 'x', sees=[C001])\n", "sees must be context"),
    ("x = nobody\n", "'nobody' is not defined"),
    ("x = facts(C000)\n", "facts needs a scene"),
    ("x = context\n", "must be called"),
    ("x = 1.5\n", "not allowed"),
])
def test_language_mistakes_are_named(src, expect):
    probs = problems_of(src)
    assert any(expect in p for p in probs), probs


def test_ending_cannot_go_to_the_whole_scene():
    src = scene_with('paragraph("action", C000, "x")', ctx="context(4) + ENDING")
    assert any("ENDING cannot be given to the whole scene" in p for p in problems_of(src))


def test_a_scene_written_twice_is_refused():
    one = scene_with('paragraph("action", C000, "x")')
    assert any("written twice" in p for p in problems_of(one + one))


# ---------------------------------------------------------------- story checks

def test_unknown_ids_and_wrong_kinds():
    src = scene_with('paragraph("action", C009, "x")', cast="[C000, C009, L003]",
                     setting="C001", ctx="canon([L099])")
    probs = problems_of(src)
    assert any("C009 is not a record" in p for p in probs)
    assert any("C001 is a character, not a location" in p for p in probs)
    assert any("L003 is a location, not a character" in p for p in probs)
    assert any("L099 is not a record" in p for p in probs)


def test_dead_people_and_destroyed_places():
    src = scene_with('dialog(C002, C000, "warn her")', cast="[C000, C002]",
                     setting="L004")
    probs = problems_of(src)
    assert any("C002 is dead" in p for p in probs)
    assert any("L004, which is destroyed" in p for p in probs)


def test_steps_must_use_the_cast():
    src = scene_with('paragraph("action", C003, "x"), '
                     'dialog(C000, C003, "ask"), dialog(C000, C000, "muse")')
    probs = problems_of(src)
    assert any("C003 is the point of view but is not in the cast" in p for p in probs)
    assert any("C003 is the listener but is not in the cast" in p for p in probs)
    assert any("cannot speak to themselves" in p for p in probs)


def test_facts_must_come_from_written_scenes():
    src = scene_with('paragraph("action", C000, "x")',
                     ctx="context(4) + facts(scenes[4]) + facts(scenes[2])")
    probs = problems_of(src, known_scenes=[0, 1])
    assert any("facts(scenes[4]) is not written before scene 4" in p for p in probs)
    assert any("scene 2 has not been written" in p for p in probs)


def test_mix_is_held_to_pythons_targets():
    # the program drifts to all dialogue; Python's sampled mix wants action too
    talk = ", ".join(f'dialog({a}, {b}, "talk")'
                     for a, b in [("C000", "C001"), ("C001", "C000")] * 4)
    src = scene_with(talk, ctx="context(4) + facts(scenes[3])")
    probs = problems_of(src, targets={4: {"ACTION": 4, "DIALOGUE": 4}})
    assert any("8 dialogue paragraphs; use 3 to 5" in p for p in probs)
    assert any("0 action paragraphs; use 3 to 5" in p for p in probs)


def test_good_program_passes_the_mix_check():
    compile_good(targets=TARGETS)


def test_word_budget():
    with pytest.raises(ProgramError) as e:
        compile_good(word_budgets={4: 3000})
    assert any("budget is 3000" in p for p in e.value.problems)
    prog = compile_good()
    compile_good(word_budgets={4: prog.scenes[0].planned_words()})


def test_unrecorded_names_in_step_text():
    src = scene_with('paragraph("action", C000, "meets Yusuf at the door")')
    probs = problems_of(src, name_check=lambda text: ["Yusuf"] if "Yusuf" in text else [])
    assert any("'Yusuf' is named but has no record" in p for p in probs)


def test_a_broken_name_check_never_refuses():
    def boom(_):
        raise RuntimeError("gauge broke")
    compile_good(name_check=boom)


def test_warnings_do_not_refuse():
    src = scene_with('paragraph("action", C000, "x", sees=ENDING), '
                     'paragraph("action", C000, "y"), paragraph("action", C000, "z")',
                     ctx="context(3)")
    prog = compile_program(src, ROSTER)
    w = " | ".join(prog.warnings)
    assert "did you mean context(4)" in w
    assert "step 1 of 3 sees the ending" in w
    assert "C000 was last in scene 3, but facts(scenes[3]) is not passed in" in w


def test_no_ending_is_warned():
    src = scene_with('paragraph("action", C000, "x")', ctx="context(4) + facts(scenes[3])")
    assert any("no step is given ENDING" in w for w in compile_program(src, ROSTER).warnings)


def test_length_moves_the_word_range():
    src = scene_with('paragraph("background", C000, "x", length="short"), '
                     'paragraph("background", C000, "y"), '
                     'paragraph("background", C000, "z", length="long")')
    s = compile_program(src, ROSTER).scenes[0].steps
    (slo, shi), (lo, hi), (llo, lhi) = (x.word_range() for x in s)
    assert slo == lo and lhi == hi and shi <= llo


# ---------------------------------------------------------------- running

class FakeRecords:
    def name(self, i):
        return ROSTER[i].name

    def describe(self, i):
        return f"{ROSTER[i].name} ({i})"

    def settled_facts(self, ids):
        return "\n".join(f"{ROSTER[i].name}: settled fact about {i}." for i in ids)

    def context(self, n):
        return f"SYNOPSIS before scene {n}."

    def facts(self, n):
        return f"FACTS of scene {n}."


BRIEF = SceneBrief(rules="RULES: no dialect spellings.",
                   loops="Who tore the page out?",
                   ending="TURN: he is protecting his sister.")


def test_run_writes_one_paragraph_per_step():
    plan = compile_good().scenes[0]
    prompts = []

    def write(prompt, max_tokens):
        prompts.append((prompt, max_tokens))
        return f"Paragraph {len(prompts)}.\nStill the same paragraph."

    text, report = run_scene(plan, FakeRecords(), BRIEF, write)
    paras = text.split("\n\n")
    assert len(paras) == 7 and paras[0] == "Paragraph 1. Still the same paragraph."
    assert [s["kind"] for s in report["steps"]][2] == "DIALOGUE"
    assert all(t > 1000 for _, t in prompts)   # room left for thinking
    # every step sees the scene so far
    assert "Paragraph 6." in prompts[6][0] and "Paragraph 6." not in prompts[5][0]


def test_every_call_gets_the_minimum():
    plan = compile_good().scenes[0]
    seen = []
    run_scene(plan, FakeRecords(), BRIEF, lambda p, t: seen.append(p) or "x")
    for p in seen:
        assert "RULES: no dialect spellings." in p
        assert "Who tore the page out?" in p
        assert "Petronilla Carpenter (C000)" in p and "William Somerville (C001)" in p
        assert "the harbour office: settled fact about L003." in p
        assert "SYNOPSIS before scene 4." in p and "FACTS of scene 3." in p


def test_only_ending_steps_see_the_turn():
    plan = compile_good().scenes[0]
    seen = []
    run_scene(plan, FakeRecords(), BRIEF, lambda p, t: seen.append(p) or "x")
    assert ["TURN:" in p for p in seen] == [False] * 6 + [True]


def test_dialog_prompt_names_speaker_listener_and_aim():
    plan = compile_good().scenes[0]
    p = step_prompt(plan, 2, FakeRecords(), BRIEF, "", "")
    assert "one speech turn by William Somerville, spoken to Petronilla Carpenter" in p
    assert "make her leave without asking about the ledger" in p
    assert "Only William Somerville speaks" in p


def test_step_sees_adds_to_the_minimum():
    src = scene_with('paragraph("action", C000, "x", sees=canon([C003]))',
                     ctx="context(4) + facts(scenes[3])")
    plan = compile_program(src, ROSTER).scenes[0]
    p = step_prompt(plan, 0, FakeRecords(), BRIEF, "", "")
    assert "Agnes Tavistock: settled fact about C003." in p
    assert "Petronilla Carpenter: settled fact about C000." in p  # still there


def test_empty_reply_is_retried_once_at_double_budget():
    plan = compile_good().scenes[0]
    calls = []

    def write(prompt, max_tokens):
        calls.append(max_tokens)
        return "" if len(calls) == 1 else "ok"

    _, report = run_scene(plan, FakeRecords(), BRIEF, write)
    assert calls[1] == calls[0] * 2 and report["steps"][0]["retried"]


def test_empty_twice_raises_so_the_caller_falls_back():
    plan = compile_good().scenes[0]
    with pytest.raises(StoryProgramRunError):
        run_scene(plan, FakeRecords(), BRIEF, lambda p, t: "  ")


# ---------------------------------------------------------------- the agent writes it

from novel_agent.story_program import author  # noqa: E402

DESCS = {"C000": "protagonist, female, adult", "C001": "clerk, male, old"}


def author_args(**kw):
    plan = compile_good().scenes[0]
    args = dict(story_context="## Story\nA harbour town.", number=4,
                brief="Intention: she confronts the clerk.\nKey change: he is protecting someone.",
                roster=ROSTER, descriptions=DESCS, targets=TARGETS[4],
                word_budget=plan.planned_words(), known_scenes=[0, 1, 2, 3])
    args.update(kw)
    return args


def fenced(src):
    return f"Here is the program.\n\n```python\n{src}\n```\nDone."


def test_author_prompt_carries_ids_targets_and_budget():
    a = author_args()
    p = author.build_prompt(a["story_context"], 4, a["brief"], ROSTER, DESCS,
                            TARGETS[4], 640, [0, 1, 2, 3])
    assert "- C000: Petronilla Carpenter (protagonist, female, adult, last in scene 3)" in p
    assert "- C002: Rowland Bosworth [dead]" in p
    assert "- L004: the old granary [destroyed]" in p
    assert "- dialog: 3 (anything from 2 to 4)" in p
    assert "- background: at most 1" in p
    assert "about 640 words" in p
    assert "Key change: he is protecting someone." in p
    assert "Earlier scenes whose facts exist: 0, 1, 2, 3" in p


def test_extract_program_from_fence_or_bare():
    assert author.extract_program(fenced("x = 1")) == "x = 1"
    assert author.extract_program("```\nx = 2\n```") == "x = 2"
    assert author.extract_program("  x = 3  ") == "x = 3"
    assert author.extract_program("") == ""


def test_agent_program_accepted_first_time():
    prompts = []
    program, report = author.author_scene_program(
        lambda p: prompts.append(p) or fenced(GOOD), **author_args())
    assert program is not None and report["accepted"] and report["attempts"] == 1
    assert program.scenes[0].number == 4 and len(prompts) == 1


def test_refused_program_goes_back_once_with_problems_then_accepted():
    bad = GOOD.replace('dialog(C001, C000, "deflect with a half-truth")',
                       'dialog(C002, C000, "deflect with a half-truth")')
    replies = iter([fenced(bad), fenced(GOOD)])
    prompts = []
    program, report = author.author_scene_program(
        lambda p: prompts.append(p) or next(replies), **author_args())
    assert program is not None and report["attempts"] == 2
    assert "Your Previous Program Was Refused" in prompts[1]
    assert "C002 is the speaker but is not in the cast" in prompts[1]
    assert 'dialog(C002, C000, "deflect' in prompts[1]   # its own program shown back


def test_refused_twice_returns_none_so_today_s_path_runs():
    program, report = author.author_scene_program(
        lambda p: "I would rather write the scene in prose.", **author_args())
    assert program is None and report["attempts"] == 2 and not report["accepted"]
    assert all(report["problems"])


def test_drifted_mix_is_sent_back():
    # the agent ignores the targets and writes all action
    drift = scene_with(", ".join(f'paragraph("action", C000, "step {i}")' for i in range(7)),
                       ctx="context(4) + facts(scenes[3])")
    replies = iter([fenced(drift), fenced(GOOD)])
    prompts = []
    program, _ = author.author_scene_program(
        lambda p: prompts.append(p) or next(replies), **author_args())
    assert program is not None
    assert "7 action paragraphs; use 1 to 3" in prompts[1]


def test_program_writing_another_scene_is_sent_back():
    extra = GOOD + '\nscenes[5] = scene([paragraph("action", C000, "x")], L003, context(5), [C000])\n'
    program, report = author.author_scene_program(lambda p: fenced(extra), **author_args())
    assert program is None
    assert "write only scenes[4]" in report["problems"][0][0]


def test_unrecorded_name_in_agent_program_is_sent_back():
    named = GOOD.replace("weighs whether he expected her", "weighs whether Yusuf warned him")
    replies = iter([fenced(named), fenced(GOOD)])
    program, report = author.author_scene_program(
        lambda p: next(replies),
        **author_args(name_check=lambda t: ["Yusuf"] if "Yusuf" in t else []))
    assert program is not None and report["attempts"] == 2
    assert any("'Yusuf'" in p for p in report["problems"][0])


# ---------------------------------------------------------------- a real novel's records

def _novel(tmp_path):
    from novel_agent.memory.entities import Character, Location, Scene
    from novel_agent.memory.entity_status import set_status
    from novel_agent.memory.manager import MemoryManager
    mm = MemoryManager(tmp_path)
    her = Character(id="C000", first_name="Petronilla", family_name="Carpenter",
                    gender="female", age_group="adult", role="protagonist")
    her.current_state.physical_state = "left arm in a sling"
    him = Character(id="C001", first_name="William", family_name="Somerville",
                    gender="male", age_group="old", role="supporting",
                    description="the harbour clerk")
    gone = Character(id="C002", first_name="Rowland", family_name="Bosworth",
                     gender="male", age_group="adult", role="minor")
    set_status(gone, "dead", 0, "S000", "he did not rise again")
    for c in (her, him, gone):
        mm.save_character(c)
    mm.save_location(Location(id="L000", name="the harbour office",
                              description="a narrow room of ledgers"))
    mm.save_scene(Scene(id="S000", tick=0, title="The Quay", pov_character_id="C000",
                        summary=["She found the ledger missing a page."],
                        key_events=["Bosworth drowned at the quay."],
                        characters_present=["C000", "C002"]))
    return mm


class _Cfg:
    def get(self, key, default=None):
        return default


def test_roster_and_records_from_a_real_memory(tmp_path):
    from novel_agent.story_program.records import (MemoryRecords, known_scenes,
                                                   roster_from_memory)
    mm = _novel(tmp_path)
    roster = roster_from_memory(mm)
    assert roster["C002"].status == "dead" and roster["C000"].last_scene == 0
    assert roster["C001"].last_scene is None and roster["L000"].kind == "location"
    assert known_scenes(mm) == [0]
    rec = MemoryRecords(mm, _Cfg())
    assert rec.name("C000") == "Petronilla Carpenter" or rec.name("C000").startswith("Petronilla")
    assert "female, adult" in rec.describe("C000")
    assert "left arm in a sling" in rec.settled_facts(["C000"])
    assert "dead" in rec.settled_facts(["C002"])
    assert "Bosworth drowned at the quay." in rec.facts(0)
    assert "Bosworth drowned at the quay." in rec.context(1)


def test_a_dead_character_is_refused_against_real_records(tmp_path):
    from novel_agent.story_program.records import known_scenes, roster_from_memory
    mm = _novel(tmp_path)
    src = ('scenes[1] = scene([dialog(C002, C000, "warn her")], L000, '
           'context(1) + facts(scenes[0]), [C000, C002])\n')
    with pytest.raises(ProgramError) as e:
        compile_program(src, roster_from_memory(mm), known_scenes=known_scenes(mm))
    assert any("C002 is dead" in p for p in e.value.problems)


def test_whole_path_on_real_records_with_a_fake_writer(tmp_path):
    from novel_agent.story_program.records import (MemoryRecords, brief_for_scene,
                                                   known_scenes, roster_from_memory)
    mm = _novel(tmp_path)
    src = ('cast = [C000, C001]\n'
           'plan = [paragraph("action", C000, "climbs to the office"),\n'
           '        dialog(C001, C000, "send her away"),\n'
           '        paragraph("thoughts", C000, "sees he is protecting someone", sees=ENDING)]\n'
           'scenes[1] = scene(plan, L000, context(1) + facts(scenes[0]), cast)\n')
    program = compile_program(src, roster_from_memory(mm), known_scenes=known_scenes(mm))
    plan = program.scenes[0]
    brief = brief_for_scene(mm, _Cfg(), {}, "C000", plan.planned_words(),
                            intention="She confronts the clerk.",
                            key_change="He is protecting someone.")
    seen = []
    text, _ = run_scene(plan, MemoryRecords(mm, _Cfg()), brief,
                        lambda p, t: seen.append(p) or "A paragraph.")
    assert text.count("A paragraph.") == 3
    assert all("Deep POV only" in p for p in seen)          # the craft rules, every call
    assert all("left arm in a sling" in p for p in seen)    # her settled facts, every call
    assert "He is protecting someone." in seen[2] and "He is protecting someone." not in seen[0]


# ---------------------------------------------------------------- checks on each paragraph

from novel_agent.agent.paragraph_checks import (Verdict, length_problem,  # noqa: E402
                                                make_check, stray_finder,
                                                summing_up_problem)


def _fit(step, word="word"):
    """A paragraph of the right length for ``step``."""
    lo, hi = step.word_range()
    return " ".join([word] * ((lo + hi) // 2)) + "."


def _strays_for(*names):
    def strays(text):
        return {"people": [n for n in names if n in text], "places": []}
    return strays


def test_length_check_has_slack():
    step = compile_good().scenes[0].steps[0]
    lo, hi = step.word_range()
    r = step.word_range()
    assert length_problem(r, _fit(step)) is None
    assert length_problem(r, " ".join(["w"] * int(lo * 0.85))) is None   # inside the slack
    assert "Write more" in length_problem(r, "Too short.")
    assert "Cut it down" in length_problem(r, " ".join(["w"] * (hi * 2)))


def test_summing_up_is_checked_on_the_last_paragraph_only():
    closing = "She knew then that nothing would ever be the same."
    assert summing_up_problem(closing, is_last=True)
    assert summing_up_problem(closing, is_last=False) is None
    assert summing_up_problem("He set the ledger down and blew out the lamp.", True) is None


def test_names_check_reads_the_paragraph_with_the_scene_so_far():
    step = compile_good().scenes[0].steps[0]

    def recurring(text):   # like the real detector: a bare name counts once it recurs
        return {"people": ["Martha"] if text.count("Martha") >= 2 else [], "places": []}

    check = make_check(recurring)
    para = _fit(step) + " Martha waved."
    r = step.word_range()
    assert not check(para, r, False, before="")                         # once: not yet a name
    v = check(para, r, False, before="Martha sat by the fire.")         # recurs: this paragraph's problem
    assert v.hard and "Martha" in v.hard[0]
    v = check(_fit(step), r, False, before="Martha sat. Martha rose.")
    assert not v.hard                                                   # not this paragraph's name


def test_failing_paragraph_is_written_again_once_and_reported():
    plan = compile_good().scenes[0]
    calls = []

    def write(prompt, max_tokens):
        calls.append(prompt)
        step = plan.steps[len([c for c in calls if "Your First Try" not in c]) - 1]
        if len(calls) == 1:
            return "Too short."               # step 1 fails its length
        return _fit(step)

    text, report = run_scene(plan, FakeRecords(), BRIEF, write, check=make_check())
    assert len(calls) == len(plan.steps) + 1
    retry = calls[1]
    assert "## Your First Try, Refused" in retry and "Too short." in retry and "Write more" in retry
    s1 = report["steps"][0]
    assert s1["rewritten"] and s1["first_try"] == "Too short."
    assert s1["problems_left"] == {"hard": [], "soft": []}
    assert not report["steps"][1]["rewritten"]
    assert "Too short." not in text


def test_soft_problem_left_after_one_rewrite_is_kept_and_recorded():
    plan = compile_good().scenes[0]
    last = plan.steps[-1]
    closing = _fit(last) + " She knew then that nothing would ever be the same."
    calls = []

    def write(prompt, max_tokens):
        calls.append(prompt)
        n = len([c for c in calls if "Your First Try" not in c])
        return closing if n == len(plan.steps) else _fit(plan.steps[n - 1])

    text, report = run_scene(plan, FakeRecords(), BRIEF, write, check=make_check())
    end = report["steps"][-1]
    assert end["rewritten"] and end["problems_left"]["soft"]
    assert text.endswith("nothing would ever be the same.")      # kept, never lost
    assert len(calls) == len(plan.steps) + 1                     # one rewrite only


def test_unrecorded_name_left_after_one_rewrite_stops_the_scene():
    plan = compile_good().scenes[0]

    def write(prompt, max_tokens):
        return _fit(plan.steps[0]) + " Martha Greaves nodded."

    with pytest.raises(StoryProgramRunError, match="Martha Greaves"):
        run_scene(plan, FakeRecords(), BRIEF, write, check=make_check(_strays_for("Martha Greaves")))


def test_unrecorded_name_repaired_by_the_rewrite():
    plan = compile_good().scenes[0]

    def write(prompt, max_tokens):
        if "Your First Try" in prompt:
            return _fit(plan.steps[0]) + " A carter nodded."
        return _fit(plan.steps[0]) + " Martha Greaves nodded." if "(1 of" in prompt else _fit(plan.steps[0])

    text, report = run_scene(plan, FakeRecords(), BRIEF, write,
                             check=make_check(_strays_for("Martha Greaves"), lengths=False))
    assert "Martha Greaves" not in text and "A carter nodded." in text
    assert report["steps"][0]["problems_first"]["hard"]
    assert "scene_names" not in report      # the finished scene is held by the tick (step 7.7)


def test_no_check_means_no_rewrites():
    plan = compile_good().scenes[0]
    calls = []
    run_scene(plan, FakeRecords(), BRIEF, lambda p, t: calls.append(p) or "Too short.")
    assert len(calls) == len(plan.steps)


def test_guide_example_ends_on_something_seen_done_or_said():
    assert "sums up" in author.LANGUAGE_GUIDE
    ending = [l for l in author.LANGUAGE_GUIDE.splitlines() if "sees=ENDING)" in l]
    assert ending and 'paragraph("action"' in ending[0]


def test_real_prose_name_detectors_hold_each_paragraph(tmp_path):
    from novel_agent.story_program.records import (MemoryRecords, brief_for_scene,
                                                   known_scenes, roster_from_memory)
    mm = _novel(tmp_path)
    src = ('cast = [C000, C001]\n'
           'plan = [paragraph("action", C000, "climbs to the office"),\n'
           '        dialog(C001, C000, "send her away", sees=ENDING)]\n'
           'scenes[1] = scene(plan, L000, context(1), cast)\n')
    plan = compile_program(src, roster_from_memory(mm), known_scenes=known_scenes(mm)).scenes[0]
    brief = brief_for_scene(mm, _Cfg(), {}, "C000", plan.planned_words())
    check = make_check(stray_finder(mm, {}), lengths=False)

    def write(prompt, max_tokens):
        if "Your First Try" in prompt:
            return "She spoke to a carter on the stair."
        if "(1 of" in prompt:
            return "She spoke to Martha Greaves on the stair."
        return '"Go home," he said.'

    text, report = run_scene(plan, MemoryRecords(mm, _Cfg()), brief, write, check=check)
    assert "Martha" not in text
    assert "Martha Greaves" in report["steps"][0]["problems_first"]["hard"][0]


def test_checks_are_not_part_of_the_story_language():
    import novel_agent.story_program as sp
    from novel_agent.story_program import program
    assert not hasattr(sp, "make_check")
    assert "check" not in program.FUNCTIONS
    import importlib.util
    assert importlib.util.find_spec("novel_agent.story_program.checks") is None


def test_every_kind_the_sampled_plan_uses_can_be_written():
    from novel_agent.agent.scene_skeleton import MODE_GUIDE
    from novel_agent.story_program.program import KINDS, PLAIN_KIND
    assert set(PLAIN_KIND) == set(MODE_GUIDE)
    assert set(KINDS.values()) | {"DIALOGUE"} == set(MODE_GUIDE)
    src = ('cast = [C000, C001]\n'
           'plan = [paragraph("setting", C000, "fog on the quay"),\n'
           '        paragraph("transition", C000, "an hour later"),\n'
           '        paragraph("appearance", C000, "the clerk, ink on his cuffs"),\n'
           '        dialog(C001, C000, "send her away", sees=ENDING)]\n'
           'scenes[4] = scene(plan, L003, context(4), cast)\n')
    plan = compile_program(src, ROSTER, targets={4: {"SETTING": 1, "TRANSITION": 1,
                                                    "CHARACTER_DESC": 1, "DIALOGUE": 1}}).scenes[0]
    assert [s.kind for s in plan.steps] == ["SETTING", "TRANSITION", "CHARACTER_DESC", "DIALOGUE"]
    lines = author.target_lines({"SETTING": 2})
    assert "- setting: 2" in lines and "- appearance: at most 1" in lines


# ---------------------------------------------------------------- prompt caching

def test_step_prompt_is_laid_out_for_caching():
    from llm_backends import CACHE_BREAK, strip_cache_breaks
    plan = compile_good().scenes[0]
    so_far = "First paragraph.\n\nSecond paragraph."
    p = step_prompt(plan, 2, FakeRecords(), BRIEF, "SCENE CONTEXT", so_far)
    pieces = p.split(CACHE_BREAK)
    # The shared part, one piece per paragraph so far, then the step's own tail.
    assert len(pieces) == 4
    assert "## Cast & Naming" in pieces[0] and "SCENE CONTEXT" in pieces[0]
    assert "First paragraph." not in pieces[0]
    assert pieces[1].startswith("## The Scene So Far") and "First paragraph." in pieces[1]
    assert pieces[2].strip() == "Second paragraph."
    assert "## Your Paragraph (3 of" in pieces[3] and "Second" not in pieces[3]
    # The model reads exactly the text it read before the marks.
    off = step_prompt(plan, 2, FakeRecords(), BRIEF, "SCENE CONTEXT", so_far,
                      cache_layout=False)
    assert CACHE_BREAK not in off and strip_cache_breaks(p) == off
    first_on = step_prompt(plan, 0, FakeRecords(), BRIEF, "", "")
    assert strip_cache_breaks(first_on) == step_prompt(plan, 0, FakeRecords(), BRIEF, "", "",
                                                       cache_layout=False)


def test_each_request_extends_the_last_ones_cached_part():
    from llm_backends import CACHE_BREAK
    plan = compile_good().scenes[0]
    seen = []
    run_scene(plan, FakeRecords(), BRIEF, lambda p, t: seen.append(p) or f"Para {len(seen)}.")
    for before, after in zip(seen, seen[1:]):
        cached = before[:before.rindex(CACHE_BREAK) + 1]
        assert after.startswith(cached)


# ---------------------------------------------------------------- checker faults found 2026-12-13
#
# Step 4's second scene was refused twice and fell back to today's writer.
# Both refusals were the checker's doing: the word count read a third low, and
# a reading error used up the only resend before the story checks had run.

from novel_agent.agent.scene_skeleton import (  # noqa: E402
    _word_range, mean_expected_words, mode_word_stats)
from novel_agent.story_program.program import expected_words  # noqa: E402

# The kind mix of the program the agent wrote for that scene (20 steps), and
# the mix Python had sampled for it (22 paragraphs, sized to 1,400 words).
REFUSED_MIX = {"transition": 1, "setting": 1, "appearance": 2, "action": 4,
               "thoughts": 1, "background": 1}
REFUSED_DIALOG = 10
SAMPLED_PLAN = (["SETTING"] + ["CHARACTER_DESC"] * 2 + ["DIALOGUE"] * 11
                + ["ACTION"] * 5 + ["INTERIORITY", "LORE", "TRANSITION"])


def mix_program(mix, dialogs, extra=""):
    steps = [f'paragraph("{kind}", C000, "step {kind} {i}")'
             for kind, n in mix.items() for i in range(n)]
    steps += [f'dialog(C000, C001, "aim {i}"{extra})' for i in range(dialogs)]
    return scene_with(", ".join(steps), ctx="context(4) + facts(scenes[3])")


def test_a_step_counts_as_its_kind_s_average_as_the_paragraph_plan_counts_it():
    plan = compile_program(mix_program(REFUSED_MIX, REFUSED_DIALOG), ROSTER).scenes[0]
    modes = [s.kind for s in plan.steps]
    assert plan.planned_words() == round(mean_expected_words(modes))
    # the average sits above the middle of the range the writer is shown
    lo, hi = _word_range("DIALOGUE")
    assert expected_words("DIALOGUE") == mode_word_stats()["DIALOGUE"]["mean"]
    assert expected_words("DIALOGUE") > (lo + hi) / 2


def test_python_s_own_sampled_plan_counts_as_about_its_budget():
    # by the old count this plan came to 1,053 words against a 1,050 floor
    counted = sum(expected_words(m) for m in SAMPLED_PLAN)
    assert 1250 <= counted <= 1550


def test_the_program_refused_as_963_words_is_inside_a_1400_word_budget():
    prog = compile_program(mix_program(REFUSED_MIX, REFUSED_DIALOG), ROSTER,
                           word_budgets={4: 1400})
    assert 1050 <= prog.scenes[0].planned_words() <= 1750


def test_short_and_long_move_a_step_s_count():
    def words(extra):
        src = scene_with(f'dialog(C000, C001, "aim"{extra})')
        return compile_program(src, ROSTER).scenes[0].steps[0].expected_words()
    assert words(', length="short"') < words("") < words(', length="long"')


def test_a_budget_refusal_says_how_the_count_is_made_and_what_to_do():
    probs = problems_of(GOOD, known_scenes=[0, 1, 2, 3], word_budgets={4: 3000})
    assert any("counts as its kind's average" in p and "add steps" in p for p in probs)


def test_refusals_are_in_plain_words():
    probs = problems_of(scene_with('dialog(C000, C000 if False else C001, "aim")'))
    assert probs == ["line 1: 'if' is not allowed; write the value itself (for a "
                     "person or place, the bare id)"]
    probs = problems_of(scene_with('transition(C000, "the lead goes over again")'))
    assert 'write paragraph("transition", pov, what)' in probs[0]
    assert "IfExp" not in probs[0]
    assert "spelt dialog" in problems_of(scene_with('dialogue(C000, C001, "aim")'))[0]


def test_a_refusal_says_how_far_the_checker_got():
    def stage(source, **kw):
        with pytest.raises(ProgramError) as e:
            compile_program(source, ROSTER, **kw)
        return e.value.stage
    assert stage(scene_with('dialog(C000, C000 if False else C001, "aim")')) == "read"
    assert stage("scenes[4] = scene(") == "read"
    assert stage(scene_with('transition(C000, "x")')) == "read"
    assert stage(GOOD, known_scenes=[0, 1, 2, 3], word_budgets={4: 3000}) == "story"


IF_LINE = GOOD.replace('dialog(C001, C000, "deflect with a half-truth")',
                       'dialog(C001, C000 if False else C000, "deflect with a half-truth")')
DEAD_SPEAKER = GOOD.replace('dialog(C001, C000, "deflect with a half-truth")',
                            'dialog(C002, C000, "deflect with a half-truth")')


def test_a_reading_error_does_not_use_up_the_story_resend():
    # the 2026-12-13 sequence: an 'if', then a story problem the first check
    # never reached, then a good program
    replies = iter([fenced(IF_LINE), fenced(DEAD_SPEAKER), fenced(GOOD)])
    prompts = []
    program, report = author.author_scene_program(
        lambda p: prompts.append(p) or next(replies), **author_args())
    assert program is not None and report["attempts"] == 3
    assert report["stages"] == ["read", "story"]
    assert "'if' is not allowed" in prompts[1]
    assert "C002 is the speaker but is not in the cast" in prompts[2]


def test_each_kind_of_refusal_gets_one_resend_only():
    asked = []
    program, report = author.author_scene_program(
        lambda p: asked.append(p) or fenced(IF_LINE), **author_args())
    assert program is None and len(asked) == 2 and report["stages"] == ["read", "read"]
    asked.clear()
    program, report = author.author_scene_program(
        lambda p: asked.append(p) or fenced(DEAD_SPEAKER), **author_args())
    assert program is None and len(asked) == 2 and report["stages"] == ["story", "story"]
    # never more than three requests, whatever the order
    replies = iter([fenced(DEAD_SPEAKER), fenced(IF_LINE), fenced(DEAD_SPEAKER)])
    asked.clear()
    program, report = author.author_scene_program(
        lambda p: asked.append(p) or next(replies), **author_args())
    assert program is None and len(asked) == 3


def test_the_agent_is_told_what_each_kind_counts_as():
    prompt = author.build_prompt(**{k: v for k, v in author_args().items()})
    avg = round(expected_words("DIALOGUE"))
    assert f"counted as {avg}" in prompt


# ---------------------------------------------------------------- story memory (step 5, off by default)

from novel_agent.story_program.records import story_memory_from_writer_context  # noqa: E402


def test_story_memory_is_off_by_default_and_changes_nothing():
    plan = compile_good().scenes[0]
    plain = step_prompt(plan, 2, FakeRecords(), BRIEF, "CTX", "First paragraph.")
    assert "## Story Memory" not in plain
    same = SceneBrief(rules=BRIEF.rules, loops=BRIEF.loops, ending=BRIEF.ending, memory="  ")
    assert step_prompt(plan, 2, FakeRecords(), same, "CTX", "First paragraph.") == plain


def test_story_memory_reaches_every_step_in_the_shared_part():
    plan = compile_good().scenes[0]
    brief = SceneBrief(rules=BRIEF.rules, loops=BRIEF.loops, ending=BRIEF.ending,
                       memory="CANON: the ledger has a page torn out.")
    for i in range(len(plan.steps)):
        p = step_prompt(plan, i, FakeRecords(), brief, "CTX", "First paragraph.")
        assert "CANON: the ledger has a page torn out." in p
        # before the scene so far, so it is part of what every step's request
        # shares and can be cached
        assert p.index("## Story Memory") < p.index("## The Scene So Far")
        # the turn still goes only to the ENDING step
        assert ("TURN: he is protecting his sister." in p) == plan.steps[i].ending


def test_story_memory_from_a_writer_context_leaves_the_ending_out():
    ctx = {"recent_context": "## The Novel\n\n**Genre:** x\n\n## Established Canon\n\n- a fact\n\n"
                             "## Recent Scenes (Full Text)\n\nThe last scene.",
           "pov_character_details": "**Name:** Petronilla",
           "scene_intention": "she confronts the clerk",
           "key_change": "he is protecting someone"}
    text = story_memory_from_writer_context(ctx)
    assert "## Established Canon" in text and "The last scene." in text
    assert "**Name:** Petronilla" in text
    assert "## The Novel" not in text
    assert "confronts the clerk" not in text and "protecting someone" not in text
    assert story_memory_from_writer_context({}) == ""
