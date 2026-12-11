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

Pure apart from the ``write`` callable: the records and the model are passed
in, so the tests run on fakes.
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Protocol, Tuple

from ..agent.scene_skeleton import MODE_GUIDE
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


def run_scene(plan: ScenePlan, records: StoryRecords, brief: SceneBrief,
              write: Callable[[str, int], str],
              tokens_for_words: Callable[[int], int] = default_tokens_for_words,
              ) -> Tuple[str, dict]:
    """(scene text, report). ``write(prompt, max_tokens)`` returns the text.

    An empty reply is retried once at double the budget; a second empty
    reply raises ``StoryProgramRunError``, and the caller falls back to
    today's writer.
    """
    scene_context = resolve(plan.context, records)
    paragraphs: List[str] = []
    report: Dict[str, object] = {"scene": plan.number, "steps": []}
    for i, step in enumerate(plan.steps):
        prompt = step_prompt(plan, i, records, brief, scene_context,
                             "\n\n".join(paragraphs))
        budget = tokens_for_words(step.word_range()[1])
        text = _clean(write(prompt, budget))
        retried = False
        if not text:
            retried = True
            text = _clean(write(prompt, budget * 2))
        if not text:
            raise StoryProgramRunError(
                f"scene {plan.number}, step {i + 1}: empty reply twice")
        paragraphs.append(text)
        report["steps"].append({
            "step": i + 1, "kind": step.kind, "who": step.who,
            "listener": step.listener, "words": len(text.split()),
            "target": list(step.word_range()), "ending": step.ending,
            "prompt_chars": len(prompt), "retried": retried,
        })
    return "\n\n".join(paragraphs), report
