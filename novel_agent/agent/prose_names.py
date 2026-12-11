"""Hold the prose to the records: no scene is saved with a name nobody minted.

Names come from the generator and from nowhere else (Ed's rule, 2026-11-04).
The records, the descriptions and the plan were already held to it; the prose
was only counted (the names and places gauges), so a writer that ignored the
"name only the cast" rule still had its scene saved: "Mr. Harker" (2026-11-05),
three walk-ons Opus named itself (2026-11-06), Valmouth and Port Annis
(2026-11-28). Ed chose on 2026-12-11: repair once, then fail.

So after the scene is written and before it is committed:

1. find the people and places the prose names with no record (the same
   detectors the gauges use, so the gauge and the hold never disagree);
2. send only the paragraphs that hold one to the model, asking it to rewrite
   each stray name as the recorded name it means or as no name ("the clerk",
   "the harbour town"), and to change nothing else;
3. splice the rewritten paragraphs back (every other paragraph stays byte for
   byte) and check the whole scene again;
4. any stray name left fails the tick, and nothing is saved.

Pure: stdlib only, no LLM, no state. The agent hook makes the one call.
"""

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .name_hygiene import foreign_names, world_words
from .partial_revision import parse_revised_blocks

# How long a rewritten paragraph may be against the one it replaces. Removing
# a name changes a few words; anything far outside this is not a repair.
MAX_GROWTH = 1.6
MIN_SHRINK = 0.6

_SEP = re.compile(r"(\n[ \t]*\n\s*)")


def split_paragraphs(text: str) -> Tuple[List[str], List[str]]:
    """The scene's paragraphs and the exact separators between them, so a
    splice can put the text back together byte for byte."""
    parts = _SEP.split(text or "")
    return parts[0::2], parts[1::2]


def join_paragraphs(paragraphs: Sequence[str], separators: Sequence[str]) -> str:
    out = []
    for i, p in enumerate(paragraphs):
        out.append(p)
        if i < len(separators):
            out.append(separators[i])
    return "".join(out)


def stray_names(text: str, people_known: Iterable[str], people_ignore: Iterable[str],
                foundation: dict, place_gauge_result: Optional[dict]) -> Dict[str, List[str]]:
    """People and places the prose names with no record.

    People: the names gauge's detector (``foreign_names`` with repeated bare
    words) against every name and nickname a record answers to, ignoring the
    foundation's world nouns and the location and faction names.
    Places: the places gauge's verdict, passed in (``place_gauge`` needs the
    location, faction and lore records, which the agent reads)."""
    foundation = foundation or {}
    f_text = " ".join(str(foundation.get(k) or "") for k in ("premise", "protagonist_archetype", "setting"))
    given = (foundation.get("protagonist_name") or "").strip()
    known = list(people_known or ()) + ([given] if given else [])
    ignore = set(people_ignore or ()) | world_words(f_text)
    people = foreign_names(text or "", known, frequent_min=3, ignore=ignore)
    places = list((place_gauge_result or {}).get("unrecorded_places") or [])
    # A word read as both is reported once, as a person.
    places = [p for p in places if p not in people]
    return {"people": people, "places": places}


def _mentions(paragraph: str, name: str) -> bool:
    return re.search(r"(?<![\w'])" + re.escape(name) + r"(?![\w])", paragraph) is not None


def paragraphs_naming(paragraphs: Sequence[str], names: Iterable[str]) -> List[int]:
    """1-based indices of the paragraphs that mention any of ``names``."""
    names = [n for n in names if n]
    return [i + 1 for i, p in enumerate(paragraphs) if any(_mentions(p, n) for n in names)]


def repair_prompt(paragraphs: Sequence[str], indices: Sequence[int], strays: Dict[str, List[str]],
                  cast: Sequence[str], places: Sequence[str]) -> str:
    """The one repair request: the marked paragraphs, the names to remove, and
    the only names the story has."""
    people = strays.get("people") or []
    unplaced = strays.get("places") or []
    lines = [
        "These paragraphs come from a novel. They use names that do not exist in the story's records.",
        "Every name in this novel is recorded, and the prose may use no other.",
        "",
        "Remove each of these names from the paragraphs:",
    ]
    if people:
        lines.append("- people: " + ", ".join(people))
    if unplaced:
        lines.append("- places: " + ", ".join(unplaced))
    lines += [
        "",
        "For each one:",
        "- if it plainly means someone in the cast list below, use that person's recorded name;",
        "- if it plainly means a recorded place below, use that place's name;",
        "- otherwise refer to the person or place without a name (\"the clerk\", \"the old woman\", "
        "\"the harbour town\", \"the river\").",
        "Never put in a new name of any kind. Change nothing else: keep every other word, the order, "
        "the punctuation and the length.",
        "",
        "## Cast (the only people with names)",
    ]
    lines += [f"- {c}" for c in cast] or ["- (none)"]
    lines += ["", "## Recorded places (the only places with names)"]
    lines += [f"- {p}" for p in places] or ["- (none)"]
    lines += [
        "",
        "## Paragraphs",
        "Return every paragraph below, each starting with its own marker such as [3], and nothing else.",
        "",
    ]
    for i in indices:
        lines.append(f"[{i}] {paragraphs[i - 1].strip()}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def apply_repair(paragraphs: Sequence[str], indices: Sequence[int], response: str
                 ) -> Tuple[List[str], List[int], List[int]]:
    """Splice the repaired paragraphs in. Returns the new paragraphs, the
    indices replaced, and the indices refused (not asked for, missing, or a
    length that says it is not a repair). Leading whitespace of the original
    paragraph is kept."""
    revised = parse_revised_blocks(response or "")
    out = list(paragraphs)
    applied, refused = [], []
    for i in indices:
        new = revised.get(i)
        old = paragraphs[i - 1]
        want = len(old.split())
        if not new:
            refused.append(i)
            continue
        got = len(new.split())
        if want and (got > want * MAX_GROWTH + 4 or got < want * MIN_SHRINK - 4):
            refused.append(i)
            continue
        lead = old[:len(old) - len(old.lstrip())]
        out[i - 1] = lead + new.strip()
        applied.append(i)
    return out, applied, refused


def repair_budget(paragraphs: Sequence[str], indices: Sequence[int], headroom: int) -> int:
    words = sum(len(paragraphs[i - 1].split()) for i in indices)
    return int(words * 2 + 200 + headroom)


def describe(strays: Dict[str, List[str]]) -> str:
    parts = []
    if strays.get("people"):
        parts.append("people " + ", ".join(strays["people"]))
    if strays.get("places"):
        parts.append("places " + ", ".join(strays["places"]))
    return "; ".join(parts)


def any_strays(strays: Dict[str, List[str]]) -> bool:
    return bool(strays.get("people") or strays.get("places"))
