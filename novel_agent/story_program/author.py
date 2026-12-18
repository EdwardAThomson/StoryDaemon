"""The agent writes a scene's story program; Python checks it and sends it back once.

Step 2 of the story-program plan. The split is the paragraph plan's
(``agent/paragraph_plan.py``), now with a program in place of JSON:

- Python owns the targets: how many paragraphs of each kind, sampled from the
  older novels for this scene's tension and word budget, and each kind's
  measured length. The agent is given them as fixed numbers.
- The agent owns the order, the people and what happens, and what each step
  sees beyond the minimum the runner always attaches.
- Python checks the program (``program.compile_program``). A refused program
  goes back with the problems listed: once when it could not be read, and
  once when the story checks refused it (three requests at most). A refusal
  with no resend left returns None and the caller keeps today's writer path,
  so a bad program never costs a scene.

Pure logic: the model call and the name check are passed in.
"""

import re
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..agent.paragraph_plan import allowed_range, total_range
from ..agent.scene_skeleton import _word_range
from .program import (WORD_BUDGET_TOLERANCE, Entity, Program, ProgramError,
                      compile_program, expected_words)

# The kinds a program writes, in plain words, with the grammar's names.
_PROGRAM_KINDS = (
    ("action", "ACTION", "events happening now: movement, physical activity"),
    ("thoughts", "INTERIORITY", "a character's thoughts, feelings, reasoning"),
    ("background", "LORE", "history, backstory, how things came to be"),
    ("setting", "SETTING", "the place: atmosphere, weather, light, objects"),
    ("appearance", "CHARACTER_DESC", "a character's looks, dress, manner, bearing"),
    ("transition", "TRANSITION", "a few words moving time or place on"),
    ("dialog", "DIALOGUE", "one speech turn by one speaker to one listener"),
)

LANGUAGE_GUIDE = """## How to Write a Scene Program

A scene program is a few lines in a small Python-like language. It is read and
checked, never run. Only these functions exist:

- `paragraph(kind, pov, what)`: one paragraph. `kind` is "action", "thoughts",
  "background", "setting", "appearance" or "transition". `pov` is the id of
  the character whose point of view it is.
  `what` is one plain sentence saying what happens.
- `dialog(speaker, listener, aim)`: one speech turn. `aim` is what the speaker
  WANTS from this turn, not the words they say; the writer chooses the words.
  When the speaker changes, write a new `dialog`.
- `scene(plan, setting, context, cast)`: the scene. `plan` is the list of steps
  in the order the reader meets them, `setting` a location id, `cast` the list
  of character ids present.
- `context(n)`: the story so far, for scene n.
- `facts(scenes[k])`: what happened in an earlier scene k.
- `canon([ids])`: settled facts about these people and places.
- `ENDING`: the scene's turn (the key change). Give it to the ONE step that
  lands the turn, near the end: `sees=ENDING`. No other step is shown the turn,
  so the earlier steps cannot give it away. Make the last step something seen,
  done or said, not a realisation spelled out: a last paragraph that sums up
  the scene is sent back.

Any step may take `sees=` (more context for that step only, joined with +) and
`length="short"` or `length="long"`.

People and places are written ONLY as ids (C001, L003), never as names. Nobody
outside the cast may speak, act or be named; refer to anyone else by role
("a clerk").

Example (scene 4; your ids, cast and events will differ):

```python
cast = [C000, C001]
before = context(4) + facts(scenes[3]) + canon([C000, C001, L003])

plan = [
    paragraph("action", C000, "arrives at the office after closing and finds the door unlocked"),
    paragraph("thoughts", C000, "weighs whether he expected her"),
    dialog(C001, C000, "make her leave without asking about the ledger"),
    dialog(C000, C001, "ask about the ledger without saying what she knows"),
    dialog(C001, C000, "deflect with a half-truth"),
    paragraph("thoughts", C000, "notices the hinges have been oiled, though he never oils them"),
    paragraph("action", C000, "sees the ledger on the shelf, a page torn out, and watches him glance at the door before he answers", sees=ENDING),
]

scenes[4] = scene(plan, L003, before, cast)
```"""

AUTHOR_PROMPT = """You are planning ONE SCENE of a novel as a scene program, before it is written.

{story_context}

## This Scene

Scene number: {number}
{brief}

## Records You May Use

Characters (only those present may be in the cast; dead or missing ones may not):
{characters}

Places:
{places}

Earlier scenes whose facts exist: {known}

{language}

## Targets for This Scene

Python has set the mix of paragraphs. Use about {n} steps in all (anything from
{total_lo} to {total_hi}), with roughly these numbers of each kind:

{target_lines}

The steps should come to about {budget} words in all. The count adds up what
each step is "counted as" above (a kind's average length, which is above the
middle of its range because a few paragraphs run long); "short" and "long"
move a step within its range, and its count with it.

## Your Task

Write the program for scene {number}. Decide the events first, then give each
step the kind that fits it: a dialog needs a speaker and a listener who are both
present, and a character alone gets action or thoughts. Give the scene the
context it needs: at least context({number}), and facts() of the earlier scene
each cast member was last in. Mark only the step that lands the turn with
sees=ENDING.

Reply with the program only, in one ```python block."""

RETRY_NOTE = """

## Your Previous Program Was Refused

Your program:

```python
{program}
```

Fix these problems and reply with the whole program again, in one ```python block:
{problems}"""


def _status_word(e: Entity) -> str:
    return f" [{e.status}]" if e.status and e.status not in ("alive", "intact") else ""


def target_lines(targets: Mapping[str, int]) -> str:
    out = []
    for word, mode, guide in _PROGRAM_KINDS:
        lo_w, hi_w = _word_range(mode)
        avg = int(round(expected_words(mode)))
        if mode in targets:
            a, b = allowed_range(targets[mode])
            out.append(f"- {word}: {targets[mode]} (anything from {a} to {b}), "
                       f"each about {lo_w}-{hi_w} words, counted as {avg}. {guide}")
        else:
            out.append(f"- {word}: at most 1, about {lo_w}-{hi_w} words, "
                       f"counted as {avg}. {guide}")
    return "\n".join(out)


def build_prompt(story_context: str, number: int, brief: str,
                 roster: Mapping[str, Entity], descriptions: Mapping[str, str],
                 targets: Mapping[str, int], word_budget: int,
                 known_scenes: Sequence[int],
                 problems: Optional[List[str]] = None,
                 previous: str = "") -> str:
    """``brief`` says what the scene is for (intention, beat, key change).
    ``descriptions`` gives a short line per id (role, gender, age)."""
    def line(e: Entity) -> str:
        desc = descriptions.get(e.id, "")
        last = (f", last in scene {e.last_scene}"
                if e.last_scene is not None else "")
        return (f"- {e.id}: {e.name}{_status_word(e)}"
                + (f" ({desc}{last})" if desc or last else ""))

    chars = [line(e) for e in roster.values() if e.kind == "character"]
    places = [line(e) for e in roster.values() if e.kind == "location"]
    n = sum(targets.values())
    lo, hi = total_range(n)
    prompt = AUTHOR_PROMPT.format(
        story_context=story_context.strip(),
        number=number, brief=brief.strip(),
        characters="\n".join(chars) or "(none)",
        places="\n".join(places) or "(none)",
        known=", ".join(str(k) for k in sorted(known_scenes)) or "none yet",
        language=LANGUAGE_GUIDE,
        n=n, total_lo=lo, total_hi=hi,
        target_lines=target_lines(targets),
        budget=word_budget,
    )
    if problems:
        prompt += RETRY_NOTE.format(
            program=previous.strip(),
            problems="\n".join(f"- {p}" for p in problems))
    return prompt


def extract_program(response: str) -> str:
    """The program text from a reply: the first fenced block, else the reply."""
    if not response:
        return ""
    fence = re.search(r"```(?:python|py)?[ \t]*\n(.*?)```", response, re.S)
    return (fence.group(1) if fence else response).strip()


def author_scene_program(generate: Callable[[str], str], story_context: str,
                         number: int, brief: str,
                         roster: Mapping[str, Entity],
                         descriptions: Mapping[str, str],
                         targets: Mapping[str, int], word_budget: int,
                         known_scenes: Sequence[int],
                         name_check: Optional[Callable[[str], List[str]]] = None,
                         ) -> Tuple[Optional[Program], dict]:
    """(program, report). The program is None when no attempt was accepted,
    and the caller then keeps today's writer path. Never raises on a bad
    reply; ``generate`` failing is the caller's to handle."""
    report: Dict[str, object] = {"attempts": 0, "accepted": False,
                                 "problems": [], "sources": [], "stages": []}
    problems: Optional[List[str]] = None
    previous = ""
    # One resend for a program that could not be read, and one for a program
    # the story checks refused. They are counted apart because a reading error
    # stops the checker before any story check runs: with a single resend, a
    # stray 'if' used it up and the program was then refused for a word count
    # it had never been told about (2026-12-13).
    resends = {"read": 1, "story": 1}
    while True:
        report["attempts"] += 1
        source = extract_program(generate(build_prompt(
            story_context, number, brief, roster, descriptions, targets,
            word_budget, known_scenes, problems, previous)))
        report["sources"].append(source)
        stage = "story"
        try:
            program = compile_program(
                source, roster, targets={number: dict(targets)},
                word_budgets={number: word_budget},
                known_scenes=known_scenes, name_check=name_check)
            other = [s.number for s in program.scenes if s.number != number]
            problems = ([f"write only scenes[{number}]; this program also writes "
                         + ", ".join(f"scenes[{k}]" for k in other)]
                        if other else [])
        except ProgramError as e:
            program, problems, stage = None, e.problems, e.stage
        report["problems"].append(problems)
        if not problems:
            report["accepted"] = True
            report["warnings"] = list(program.warnings)
            return program, report
        report["stages"].append(stage)
        if not resends.get(stage):
            return None, report
        resends[stage] -= 1
        previous = source


__all__ = ["LANGUAGE_GUIDE", "WORD_BUDGET_TOLERANCE", "author_scene_program",
           "build_prompt", "extract_program", "target_lines"]
