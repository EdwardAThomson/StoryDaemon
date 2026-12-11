"""Free checks on each paragraph as the runner writes it (2026-12-11).

The program checker reads the program before any prose exists, so it cannot
see what the writer does with a step. These checks read each paragraph the
moment it comes back, so a fault costs one paragraph's rewrite rather than a
scene's. Three checks, all pure, no model calls:

- **names** (hard): the paragraph names a person or place with no record.
  The same detectors that hold a whole scene since 2026-12-11
  (``agent/prose_names.stray_names``), passed in as ``strays`` because they
  need the novel's records.
- **summing up** (soft, last paragraph only): ``line_faults.closing_reflection``,
  the existing free detector for a closing paragraph that sums up or looks
  ahead in general terms. It is a word list: it misses a summary in other
  words and can fire on a counterfactual ("she would never have known").
- **length** (soft): the paragraph's words fall outside its step's measured
  range, with ``LENGTH_SLACK`` either side, since the writer lands near the
  edges and a rewrite for two words is money for nothing.

The runner writes a paragraph that fails again once, with the problems named.
A hard problem still there after that stops the scene (Ed's rule for names:
repair once, then fail); a soft one is kept and recorded in the report.
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .program import Step

LENGTH_SLACK = 0.2


@dataclass
class Verdict:
    hard: List[str] = field(default_factory=list)
    soft: List[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.hard or self.soft)

    def problems(self) -> List[str]:
        return self.hard + self.soft

    def to_dict(self) -> Dict[str, List[str]]:
        return {"hard": list(self.hard), "soft": list(self.soft)}


Strays = Callable[[str], Dict[str, List[str]]]


def length_problem(step: Step, text: str) -> Optional[str]:
    lo, hi = step.word_range()
    n = len(text.split())
    if n < int(lo * (1 - LENGTH_SLACK)):
        return f"It is {n} words; this paragraph must be about {lo}-{hi} words. Write more."
    if n > int(hi * (1 + LENGTH_SLACK)) + 1:
        return f"It is {n} words; this paragraph must be about {lo}-{hi} words. Cut it down."
    return None


def summing_up_problem(text: str, is_last: bool) -> Optional[str]:
    if not is_last:
        return None
    from ..agent.line_faults import closing_reflection
    if closing_reflection(text):
        return ("It is the scene's last paragraph and it sums up or looks ahead in general "
                "terms. Do not explain what the scene meant or what will follow: end on "
                "something seen, done or said.")
    return None


def names_problem(strays: Dict[str, List[str]]) -> Optional[str]:
    people = list(strays.get("people") or [])
    places = list(strays.get("places") or [])
    if not people and not places:
        return None
    parts = []
    if people:
        parts.append("people " + ", ".join(people))
    if places:
        parts.append("places " + ", ".join(places))
    return (f"It names {' and '.join(parts)}, who have no record. Use only the names in "
            f"Cast & Naming and The Setting; refer to anyone or anywhere else without a "
            f"name (\"a carter\", \"the inn\").")


def _mentions(text: str, name: str) -> bool:
    import re
    return re.search(r"(?<![\w'])" + re.escape(name) + r"(?![\w])", text) is not None


class ParagraphCheck:
    """The checks the runner uses. ``strays(text)`` returns
    ``{"people": [...], "places": [...]}`` that a text names with no record;
    without it the names check is skipped (the tests on fakes, or a caller
    with no records).

    The names detectors count a bare first name only when it recurs, so a
    paragraph is read together with the scene so far, and only the names
    this paragraph itself uses are its problem. ``scene_strays`` reads the
    whole finished scene, the backstop for a name that only recurs across
    paragraphs that each passed alone."""

    def __init__(self, strays: Optional[Strays] = None,
                 lengths: bool = True, summing_up: bool = True):
        self.strays = strays
        self.lengths = lengths
        self.summing_up = summing_up

    def scene_strays(self, text: str) -> Dict[str, List[str]]:
        if self.strays is None:
            return {"people": [], "places": []}
        found = self.strays(text)
        return {"people": list(found.get("people") or []),
                "places": list(found.get("places") or [])}

    def __call__(self, step: Step, text: str, is_last: bool, before: str = "") -> Verdict:
        v = Verdict()
        if self.strays is not None:
            found = self.scene_strays((before + "\n\n" + text) if before else text)
            mine = {k: [n for n in names if _mentions(text, n)] for k, names in found.items()}
            p = names_problem(mine)
            if p:
                v.hard.append(p)
        if self.summing_up:
            p = summing_up_problem(text, is_last)
            if p:
                v.soft.append(p)
        if self.lengths:
            p = length_problem(step, text)
            if p:
                v.soft.append(p)
        return v


def make_check(strays: Optional[Strays] = None, lengths: bool = True,
               summing_up: bool = True) -> ParagraphCheck:
    return ParagraphCheck(strays, lengths=lengths, summing_up=summing_up)
