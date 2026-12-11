"""Write one scene from a compiled story program: one model call per step.

What each call sees comes in two parts.

**The minimum, attached by Python to every call, which a program cannot
remove:**

- the writing rules (``SceneBrief.rules``: the craft rules, style counts,
  personas and language rules the writer already gets);
- the cast list, names filled in from the records, and the setting;
- the settled facts for every person and place named in that step (deaths,
  injuries, destroyed places: ``StoryRecords.settled_facts``);
- the open loops the scene's beat names (``SceneBrief.loops``).

**What the program chooses:** the scene's context (``context(n)``,
``facts(scenes[n])``, ``canon([...])``), each step's extra ``sees``, and the
scene's turn (``SceneBrief.ending``: the beat and key change), which only a
step marked ``sees=ENDING`` is shown. Every step also sees the scene so far.

The beat itself rides with the ending rather than with the minimum: the beat
names the scene's outcome, and an early call shown the outcome gives it away
(2026-11-01 diagnosis of sectioned writing, where section 1 landed the reveal
and the rest re-performed it).

The prompt is laid out with the repeated parts first (rules, cast, setting,
scene context) so a provider can reuse them across the scene's calls.

Each paragraph can be checked as it comes back (``checks.py``: unrecorded
names, a last paragraph that sums up, length). A paragraph that fails is
written again once with the problems named; a hard problem left after that
stops the scene, a soft one is kept and recorded in the report.

Pure apart from the ``write`` callable: the records and the model are passed
in, so the tests run on fakes.
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Protocol, Tuple

from ..agent.scene_skeleton import MODE_GUIDE
from .checks import ParagraphCheck, Verdict
from .program import PLAIN_KIND, Ref, ScenePlan, Step


class StoryRecords(Protocol):
    """Read access to the story's records. Every method returns plain text."""

    def name(self, entity_id: str) -> str: ...

    def describe(self, entity_id: str) -> str:
        """One cast line: name, gender, age group, persona, role."""

    def settled_facts(self, entity_ids: List[str]) -> str:
        """Settled facts about these records: status, injuries, deaths."""

    def context(self, scene_number: int) -> str:
        """The story so far that this scene should know: synopsis, last summary."""

    def facts(self, scene_number: int) -> str:
        """The facts extracted from a written scene."""


@dataclass
class SceneBrief:
    rules: str = ""      # the minimum: writing rules for every call
    loops: str = ""      # the minimum: the open loops the beat names
    ending: str = ""     # only for steps marked ENDING: the beat and key change


class StoryProgramRunError(RuntimeError):
    pass


def resolve(refs: List[Ref], records: StoryRecords) -> str:
    """The text of a list of context pieces, each under its own heading."""
    parts = []
    for r in refs:
        if r.what == "context":
            body, head = records.context(r.scene), f"The story so far (for scene {r.scene})"
        elif r.what == "facts":
            body, head = records.facts(r.scene), f"What happened in scene {r.scene}"
        else:
            body = records.settled_facts(list(r.ids))
            head = "Settled facts about " + ", ".join(records.name(i) for i in r.ids)
        if body and body.strip():
            parts.append(f"### {head}\n\n{body.strip()}")
    return "\n\n".join(parts)


def _step_ids(step: Step, setting: str) -> List[str]:
    """Every record this step names: who, the listener, the setting, canon ids."""
    ids = [step.who] + ([step.listener] if step.listener else []) + [setting]
    for r in step.sees:
        ids += list(r.ids)
    out = []
    for i in ids:
        if i and i not in out:
            out.append(i)
    return out


def step_task(step: Step, records: StoryRecords) -> str:
    lo, hi = step.word_range()
    if step.kind == "DIALOGUE":
        speaker, listener = records.name(step.who), records.name(step.listener)
        return (f"Write ONE paragraph of about {lo}-{hi} words: one speech turn by "
                f"{speaker}, spoken to {listener}.\n"
                f"What {speaker} wants from this turn: {step.text}\n"
                f"That is an aim, not a line to quote: choose the words yourself. "
                f"Only {speaker} speaks in this paragraph.")
    pov = records.name(step.who)
    return (f"Write ONE paragraph of {PLAIN_KIND[step.kind]} ({MODE_GUIDE[step.kind]}), "
            f"about {lo}-{hi} words, from {pov}'s point of view.\n"
            f"What happens: {step.text}")


def step_prompt(plan: ScenePlan, index: int, records: StoryRecords,
                brief: SceneBrief, scene_context: str, scene_so_far: str) -> str:
    """The whole request for step ``index`` (0-based) of ``plan``."""
    step = plan.steps[index]
    cast = "\n".join(f"- {records.describe(c)}" for c in plan.cast)
    parts = [
        "You are writing one paragraph of a scene in a novel. The scene is "
        "written one paragraph at a time; continue it from where it stands.",
    ]
    if brief.rules.strip():
        parts.append(f"## Writing Rules\n\n{brief.rules.strip()}")
    parts.append(f"## Cast & Naming\n\nOnly these people may be named.\n\n{cast}")
    parts.append(f"## The Setting\n\n{records.describe(plan.setting)}")
    if scene_context.strip():
        parts.append(f"## What This Scene Knows\n\n{scene_context.strip()}")
    if brief.loops.strip():
        parts.append(f"## Open Questions This Scene Touches\n\n{brief.loops.strip()}")
    parts.append("## The Scene So Far\n\n"
                 + (scene_so_far.strip() or "(nothing yet: this is the first paragraph)"))
    settled = records.settled_facts(_step_ids(step, plan.setting))
    if settled and settled.strip():
        parts.append(f"## Settled Facts for This Paragraph\n\n{settled.strip()}")
    extra = resolve(step.sees, records)
    if extra:
        parts.append(f"## Also Known for This Paragraph\n\n{extra}")
    if step.ending and brief.ending.strip():
        parts.append(f"## Where the Scene Turns\n\n{brief.ending.strip()}\n\n"
                     f"This paragraph may land the turn.")
    parts.append(f"## Your Paragraph ({index + 1} of {len(plan.steps)})\n\n"
                 f"{step_task(step, records)}\n\n"
                 f"Reply with the paragraph only: no heading, no notes.")
    return "\n\n".join(parts)


def default_tokens_for_words(words: int) -> int:
    """Answer-sized budget plus room for a reasoning model's thinking."""
    return int(words * 1.6) + 1000


def _clean(text: Optional[str]) -> str:
    text = (text or "").strip()
    # a paragraph, not several: keep line breaks out of one step's output
    return " ".join(line.strip() for line in text.splitlines() if line.strip())


RETRY_NOTE = """## Your First Try, Refused

{text}

It was refused:
{problems}

Write the paragraph again, fixing that and keeping everything else the task asks."""


def retry_prompt(prompt: str, text: str, verdict: Verdict) -> str:
    """The step's own request with the refused paragraph and its problems added."""
    return prompt + "\n\n" + RETRY_NOTE.format(
        text=text, problems="\n".join(f"- {p}" for p in verdict.problems()))


def _write_once(write, prompt: str, budget: int) -> Tuple[str, bool]:
    """(text, retried): an empty reply is retried once at double the budget."""
    text = _clean(write(prompt, budget))
    if text:
        return text, False
    return _clean(write(prompt, budget * 2)), True


def run_scene(plan: ScenePlan, records: StoryRecords, brief: SceneBrief,
              write: Callable[[str, int], str],
              tokens_for_words: Callable[[int], int] = default_tokens_for_words,
              check: Optional[ParagraphCheck] = None,
              ) -> Tuple[str, dict]:
    """(scene text, report). ``write(prompt, max_tokens)`` returns the text.

    An empty reply is retried once at double the budget; a second empty
    reply raises ``StoryProgramRunError``, and the caller falls back to
    today's writer. With ``check``, a paragraph that fails is written again
    once with its problems named; the second try is kept unless it has
    more hard problems than the first, and a hard problem left raises
    ``StoryProgramRunError`` (nothing is saved).
    """
    scene_context = resolve(plan.context, records)
    paragraphs: List[str] = []
    prompts: List[str] = []
    report: Dict[str, object] = {"scene": plan.number, "steps": []}
    for i, step in enumerate(plan.steps):
        prompt = step_prompt(plan, i, records, brief, scene_context,
                             "\n\n".join(paragraphs))
        budget = tokens_for_words(step.word_range()[1])
        text, retried = _write_once(write, prompt, budget)
        if not text:
            raise StoryProgramRunError(
                f"scene {plan.number}, step {i + 1}: empty reply twice")
        is_last = i == len(plan.steps) - 1
        before = "\n\n".join(paragraphs)
        first = check(step, text, is_last, before) if check else Verdict()
        left, rewritten, first_text = first, False, ""
        if first:
            again, _ = _write_once(write, retry_prompt(prompt, text, first), budget)
            if again:
                second = check(step, again, is_last, before)
                if len(second.hard) <= len(first.hard):
                    first_text, text, left, rewritten = text, again, second, True
        if left.hard:
            raise StoryProgramRunError(
                f"scene {plan.number}, step {i + 1}: still failing after one rewrite: "
                + " ".join(left.hard))
        paragraphs.append(text)
        prompts.append(prompt)
        entry = {
            "step": i + 1, "kind": step.kind, "who": step.who,
            "listener": step.listener, "words": len(text.split()),
            "target": list(step.word_range()), "ending": step.ending,
            "prompt_chars": len(prompt), "retried": retried,
        }
        if check:
            entry.update({"problems_first": first.to_dict(), "rewritten": rewritten,
                          "problems_left": left.to_dict()})
            if rewritten:
                entry["first_try"] = first_text
        report["steps"].append(entry)
    if check:
        report["scene_names"] = _hold_scene_names(plan, paragraphs, prompts, write,
                                                  tokens_for_words, check)
    return "\n\n".join(paragraphs), report


def _hold_scene_names(plan, paragraphs, prompts, write, tokens_for_words, check) -> dict:
    """The backstop over the whole scene: a person or place the finished
    scene names with no record (a bare name that only recurs across
    paragraphs) gets one rewrite of each paragraph that uses it; any still
    there raises, so nothing is saved."""
    from .checks import _mentions, names_problem
    found = check.scene_strays("\n\n".join(paragraphs))
    names = found["people"] + found["places"]
    result = {"found": found, "rewritten": []}
    if not names:
        return result
    problem = names_problem(found)
    for i, para in enumerate(paragraphs):
        if not any(_mentions(para, n) for n in names):
            continue
        step = plan.steps[i]
        again, _ = _write_once(write, retry_prompt(prompts[i], para, Verdict(hard=[problem])),
                               tokens_for_words(step.word_range()[1]))
        if again:
            paragraphs[i] = again
            result["rewritten"].append(i + 1)
    left = check.scene_strays("\n\n".join(paragraphs))
    result["left"] = left
    if left["people"] or left["places"]:
        raise StoryProgramRunError(
            f"scene {plan.number}: names with no record left after one rewrite: "
            + ", ".join(left["people"] + left["places"]))
    return result
