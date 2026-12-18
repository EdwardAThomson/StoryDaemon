"""Free checks on a paragraph just written (2026-12-11).

General writing checks, kept out of any one way of writing: the story
program runner calls them after each writing call, and sectioned writing
could call them the same way. They read a paragraph the moment it comes
back, so a fault costs one paragraph's rewrite rather than a scene's.
Three checks, all pure, no model calls:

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

A caller writes a paragraph that fails again once, with the problems named.
A hard problem still there after that stops the scene (Ed's rule for names:
repair once, then fail); a soft one is kept and recorded. The whole finished
scene is held separately by the tick's own name hold (step 7.7).
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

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


def length_problem(word_range: Tuple[int, int], text: str) -> Optional[str]:
    lo, hi = word_range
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
    """``check(text, word_range, is_last, before)`` -> Verdict.

    ``strays(text)`` returns ``{"people": [...], "places": [...]}`` that a
    text names with no record (``stray_finder`` builds it from a novel's
    records); without it the names check is skipped. The names detectors
    count a bare first name only when it recurs, so a paragraph is read
    together with the scene so far (``before``), and only the names this
    paragraph itself uses are its problem."""

    def __init__(self, strays: Optional[Strays] = None,
                 lengths: bool = True, summing_up: bool = True):
        self.strays = strays
        self.lengths = lengths
        self.summing_up = summing_up

    def __call__(self, text: str, word_range: Optional[Tuple[int, int]] = None,
                 is_last: bool = False, before: str = "") -> Verdict:
        v = Verdict()
        if self.strays is not None:
            found = self.strays((before + "\n\n" + text) if before else text)
            mine = {k: [n for n in (found.get(k) or []) if _mentions(text, n)]
                    for k in ("people", "places")}
            p = names_problem(mine)
            if p:
                v.hard.append(p)
        if self.summing_up:
            p = summing_up_problem(text, is_last)
            if p:
                v.soft.append(p)
        if self.lengths and word_range:
            p = length_problem(word_range, text)
            if p:
                v.soft.append(p)
        return v


def make_check(strays: Optional[Strays] = None, lengths: bool = True,
               summing_up: bool = True) -> ParagraphCheck:
    return ParagraphCheck(strays, lengths=lengths, summing_up=summing_up)


def stray_finder(memory, state: dict) -> Strays:
    """The prose name hold's detectors over a novel's records: a function
    returning ``{"people": [...], "places": [...]}`` that a text names with
    no record (``prose_names.stray_names`` with the inputs
    ``StoryAgent._prose_strays`` gives it: every name, nickname and claimed
    name a record answers to, the location and faction names, and the
    imported world's lore)."""
    from ..world_import import WORLDGEN_TAG
    from .name_hygiene import world_words
    from .place_names import place_gauge
    from .prose_names import stray_names
    known, people, ignore, places = [], [], set(), []
    for cid in memory.list_characters():
        c = memory.load_character(cid)
        if not c:
            continue
        people.append(c.full_name)
        known.append(c.full_name)
        known.extend(c.nicknames or [])
        meta = c.metadata or {}
        known.extend(list(meta.get("replaced_names") or [])
                     + list(meta.get("unminted_names_in_description") or []))
    foundation = (state or {}).get("story_foundation") or {}
    ignore |= world_words(" ".join(str(foundation.get(k) or "") for k in ("premise", "setting")))
    for loader, lister in ((memory.load_location, memory.list_locations),
                           (memory.load_faction, memory.list_factions)):
        for i in lister():
            e = loader(i)
            if e and getattr(e, "name", ""):
                places.append(e.name)
                ignore.add(e.name)
                ignore.update(e.name.split())
    for item in memory.load_all_lore():
        if WORLDGEN_TAG in (item.tags or []):
            places.append(item.content)

    def strays(text: str) -> Dict[str, List[str]]:
        return stray_names(text, known, ignore, foundation,
                           place_gauge(text, places, people, foundation))
    return strays
