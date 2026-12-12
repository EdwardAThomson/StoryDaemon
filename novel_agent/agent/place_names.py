"""Place-names gauge (tick step 8.6, instrument only, 2026-11-28).

The names gauge in ``name_hygiene`` is after people. This is its partner for
places: which places the prose names that the story never recorded. A place is
known when it is a location record, a faction, a word of an imported world's
lore (its ranges and rivers are lore, not locations), or a capitalised word of
the foundation (the author's own setting). Lore extracted from the prose does
not count, or an invented place would be "known" one scene later. Anything else the prose names as a
place was invented by the writer.

Pure: stdlib only, no LLM, no state; the caller must guard it so a gauge
failure never costs a scene. Nothing reads its result.
"""

import re
from typing import Iterable, List, Set

from .name_hygiene import (LOWER_WORD_RE, NOT_NAMES, PLACE_WORDS, TITLES, WORD,
                           known_name_parts)

_WORD = WORD
_NAME = _WORD + r"(?:\s+" + _WORD + r"){0,2}"

# Words after which a capitalised word is very likely a place: "rode to
# Wexmoor", "the road from Carrow". "of" is left out ("the son of Aldric").
_PREPOSITIONS = ("in", "at", "to", "from", "toward", "towards", "into", "near",
                 "beyond", "across", "through", "past", "outside", "inside",
                 "around", "reach", "reached", "reaching", "leaving", "left",
                 "entered", "since", "via", "off", "along")
_AFTER_PREPOSITION_RE = re.compile(
    r"\b(?:" + "|".join(_PREPOSITIONS) + r")\s+(?:the\s+)?(" + _NAME + r")(?!'s\b)")

# Heads that mark a place on their own. The person gauge's PLACE_WORDS also
# holds institutions (Company, Society, Ship); only the geographic ones are
# used here.
_NOT_PLACES = {'Expedition', 'Company', 'Survey', 'Office', 'Society',
               'Institute', 'Ship', 'Brig'}
PLACE_HEADS = (set(PLACE_WORDS) - _NOT_PLACES) | {
    'Isle', 'Isles', 'Marsh', 'Moor', 'Fen', 'Ford', 'Gate', 'Pass', 'Peak',
    'Peaks', 'Mountains', 'Vale', 'Dale', 'Glen', 'Downs', 'Heath', 'Field',
    'Fields', 'Square', 'Lane', 'Market', 'Quay', 'Wharf', 'Docks', 'Gulf',
    'Coast', 'Shore', 'Desert', 'Plain', 'Plains', 'Abbey', 'Priory',
    'Temple', 'Citadel', 'Manor', 'Court', 'Park', 'Inn', 'Tavern', 'Mill',
    'Spire', 'Falls', 'Springs', 'Well', 'Wells', 'Crossing', 'Hollow',
}
# Bodies, not places: "the Authority of Transit", "a query from Control", "the
# Hydrographic Office". A candidate ending in one is dropped.
INSTITUTIONS = {
    'Authority', 'Control', 'Command', 'Society', 'Council', 'Office', 'Bureau',
    'Ministry', 'Board', 'Guild', 'Company', 'Admiralty', 'Navy', 'Army',
    'Committee', 'Assembly', 'Service', 'Department', 'Agency', 'Directorate',
    'Stage', 'Section', 'Division', 'Deck', 'Level',
}
_HEAD = r"(?:" + "|".join(sorted(PLACE_HEADS)) + r")"
# "Graywater Bay", "Saltmarsh Abbey": one or two capitalised words + a head.
_NAME_THEN_HEAD_RE = re.compile(r"\b(" + _WORD + r"(?:\s+" + _WORD + r")?\s+" + _HEAD + r")\b")
# "Isle of Wyn", "Bay of Kells".
_HEAD_OF_NAME_RE = re.compile(r"\b(" + _HEAD + r"\s+of\s+(?:the\s+)?" + _WORD + r")\b")

_VERBS = (r"(?:said|asked|replied|answered|shouted|whispered|muttered|called|"
          r"told|nodded|smiled|frowned|laughed|sighed)")
_PERSON_RES = (
    re.compile(r"\b(" + _WORD + r")\s+" + _VERBS + r"\b"),            # Eustace said
    re.compile(r"\b" + _VERBS + r"\s+(" + _WORD + r")\b"),            # said Eustace
    re.compile(r"\b(?:" + "|".join(sorted(TITLES)) + r")\.?\s+(" + _WORD + r")\b"),
    re.compile(r"\b(" + _WORD + r")'s\b"),                             # Berkeley's survey
)


def _plain(text: str) -> str:
    return (text or "").replace("\u2019", "'").replace("\u2018", "'")


def _person_words(text: str) -> List[str]:
    """Words the prose treats as a person: a speaker, a titled name, an owner.
    These are the names gauge's to report and are kept out of this one. A
    place used as an owner ("Valmouth's harbour") is lost to the gauge; the
    person-shaped patterns of ``name_hygiene.candidate_names`` are not used,
    since "a schoolmaster in Edinburgh who" reads there as a person."""
    out = []
    for rx in _PERSON_RES:
        out.extend(m.group(1) for m in rx.finditer(_plain(text)) if m.group(1) not in NOT_NAMES)
    return out


def _strip(candidate: str) -> str:
    words = candidate.split()
    # "to Arthur's cabin" names a person's thing, not a place.
    if words and re.search(r"'s$", words[-1]):
        return ""
    while words and (words[0] in TITLES or words[0] in NOT_NAMES):
        words = words[1:]
    while words and words[-1] in NOT_NAMES:
        words = words[:-1]
    return " ".join(words)


def candidate_places(text: str) -> List[str]:
    """Place-shaped spans in ``text``, sorted. A word the same text also uses
    in lower case is a common word ("to Port" vs "the port") and is dropped,
    unless it is the head of a compound ("Graywater Bay")."""
    text = _plain(text)
    lowered = set(LOWER_WORD_RE.findall(text))
    found: Set[str] = set()
    for rx in (_NAME_THEN_HEAD_RE, _HEAD_OF_NAME_RE):
        for m in rx.finditer(text):
            c = _strip(m.group(1))
            words = c.split()
            if len(words) >= 2 and not any(
                    w.lower() in lowered for w in words if w not in PLACE_HEADS and w != "of"):
                found.add(c)
    for m in _AFTER_PREPOSITION_RE.finditer(text):
        c = _strip(m.group(1))
        if not c or c.split()[-1] in INSTITUTIONS:
            continue
        if any(w.lower() in lowered for w in c.split()):
            continue
        found.add(c)
    # A span contained in a longer span found here is the same place.
    return sorted(c for c in found
                  if not any(c != o and re.search(r"\b" + re.escape(c) + r"\b", o) for o in found))


def place_gauge(text: str, known_places: Iterable[str], people: Iterable[str],
                foundation: dict) -> dict:
    """Which places the prose names that the story never recorded.

    ``known_places``: location, faction and lore names. ``people``: the
    roster, so a known person after "to" ("turned to Hester") is not read as
    a place. ``foundation``: the state's story_foundation dict; its
    capitalised words are the author's and count as known."""
    text = _plain(text)
    foundation = foundation or {}
    f_text = " ".join(str(foundation.get(k) or "") for k in
                      ("premise", "protagonist_archetype", "setting", "genre", "tone"))
    known = known_name_parts(known_places)
    known |= {w.lower() for w in re.findall(_WORD, f_text)}
    persons = known_name_parts(people)
    # A person the prose names without a record ("summoned Eustace") is the
    # names gauge's to report; it is not read here as a place.
    persons |= known_name_parts(_person_words(text))
    unrecorded = []
    for c in candidate_places(text):
        words = [w for w in c.split() if w not in PLACE_HEADS and w != "of"]
        if not words:
            continue
        if c.lower() in known or all(w.lower() in known for w in words):
            continue
        if all(w.lower() in persons for w in words):
            continue
        unrecorded.append(c)
    mentions = sum(len(re.findall(r"\b" + re.escape(p) + r"\b", text or "")) for p in unrecorded)
    return {"unrecorded_places": unrecorded, "unrecorded_place_mentions": mentions}
