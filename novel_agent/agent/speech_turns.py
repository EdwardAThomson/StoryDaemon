"""Speech-turn gauge: does each DIALOGUE paragraph hold one speaker's turn?

The paragraph plan declares each DIALOGUE item ONE speech turn by ONE
speaker, and the model-made plan names that speaker. The rule is only asked
for in the prompt. Until now it was checked by counting quotation spans (a
paragraph with more than two failed), which miscounts both ways: one speaker
interrupted by a tag ("Come in," she said, "and sit.") is two spans, and two
speakers with a short line each ("Yes," said A. "No," said B.) is also two.

This gauge reads who is speaking instead. For each DIALOGUE paragraph it
lists the people named by speech tags and by action beats that run into the
speech, and reports a paragraph as mixed when two different people are
named, or when two quotations stand back to back with nothing between them
(a reply). Where the plan named a speaker, it also
reports a paragraph whose tags name someone else. A paragraph whose speech
carries no named tag (a pronoun, or none) is counted as unattributed, not as
a fault.

Pure logic, stdlib only, reusing the tag patterns of ``voices.py``. Gauge
only: nothing reads it for decisions (the project's instrument-first rule).
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .voices import (NOT_NAMES, PRONOUNS, QUOTE_RE, Q, TAG_AFTER, TAG_BEFORE,
                     TITLE, canonical)
import re


def _narration(paragraph: str) -> str:
    return QUOTE_RE.sub(Q, paragraph)


def speech_spans(paragraph: str) -> int:
    return len(QUOTE_RE.findall(paragraph))


_NAME_HEAD = re.compile(rf"(?:^|[.!?]\s+)(?P<who>{TITLE}?[A-Z][a-zé'’-]+(?:\s+[A-Z][a-zé'’-]+)?)\b[^.!?{Q}]*[.!?,:—–-]?\s*{Q}")
_BACK_TO_BACK = re.compile(rf"{Q}\s*{Q}")


def _ok_name(who: str) -> bool:
    if who in PRONOUNS or who == "I":
        return False
    return who.split()[0] not in NOT_NAMES or who.lower().startswith("the ")


def tagged_speakers(paragraph: str, known: Optional[Sequence[str]] = None) -> List[str]:
    """Named speakers in the paragraph, in order, distinct.

    A speaker is named by a speech tag ("Yusuf said") or by an action beat
    whose sentence opens with a name and runs straight into the speech
    (Yusuf glanced at the chart. "Edmund wants many things."), the way a
    novel hands the floor to someone without a tag. Pronoun tags name
    nobody and are left out. ``known`` maps a surname or first name onto one
    full name ("Darcy" and "Mr. Darcy" agree).
    """
    narr = _narration(paragraph)
    if Q not in narr:
        return []
    hits = []
    cast = list(known or [])
    for rx in TAG_AFTER + TAG_BEFORE + [_NAME_HEAD]:
        for m in rx.finditer(narr):
            who = re.sub(r"['’]s$", "", m.group("who"))
            if not _ok_name(who) or who.endswith("ing"):
                continue
            # With a cast to go by, only its people count: a sentence can
            # open with any capitalised word ("From the beach Walter...").
            if cast and not any(_same_person(who, c) for c in cast):
                continue
            hits.append((m.start("who"), canonical(who, cast)))
    out: List[str] = []
    for _, who in sorted(hits):
        if who not in out:
            out.append(who)
    return out


def back_to_back(paragraph: str) -> bool:
    """Two quotations with nothing between them: in English prose a new
    speaker, since one speaker's speech would stay inside one quotation."""
    return bool(_BACK_TO_BACK.search(_narration(paragraph)))


def _same_person(a: str, b: str) -> bool:
    strip = lambda s: re.sub(rf"^{TITLE}", "", s).split()
    pa, pb = strip(a), strip(b)
    return bool(pa and pb and (pa[0] == pb[0] or pa[-1] == pb[-1]))


@dataclass
class TurnReport:
    dialogue_items: int = 0
    with_speech: int = 0
    unattributed: int = 0          # speech, but no named tag
    mixed: List[Dict] = field(default_factory=list)        # two named speakers
    wrong_speaker: List[Dict] = field(default_factory=list)  # named, not the planned one
    over_two_spans: int = 0        # the old quote-span count, for comparison
    aligned: bool = True           # one paragraph per plan item

    def as_dict(self) -> Dict:
        n = self.with_speech
        return {
            "dialogue_items": self.dialogue_items,
            "with_speech": n,
            "unattributed": self.unattributed,
            "one_speaker_share": round(1 - len(self.mixed) / n, 3) if n else None,
            "planned_speaker_share": (round(1 - len(self.wrong_speaker) / n, 3)
                                      if n and self.aligned else None),
            "old_span_measure_share": (round(1 - self.over_two_spans / self.dialogue_items, 3)
                                       if self.dialogue_items else None),
            "mixed": self.mixed,
            "wrong_speaker": self.wrong_speaker,
        }


def check_turns(paragraphs: Sequence[str], skeleton: Sequence[str],
                planned: Optional[Sequence[str]] = None,
                cast: Optional[Sequence[str]] = None) -> TurnReport:
    """Check paragraph i against plan item i (paired by position).

    ``planned`` gives the plan's speaker name per item ("" where none);
    ``cast`` is the list of full names, so short tags resolve to them.
    """
    rep = TurnReport(aligned=len(paragraphs) == len(skeleton))
    known = list(cast or [])
    for i, (par, kind) in enumerate(zip(paragraphs, skeleton)):
        if str(kind).upper() != "DIALOGUE":
            continue
        rep.dialogue_items += 1
        if speech_spans(par) > 2:
            rep.over_two_spans += 1
        if not speech_spans(par):
            continue
        rep.with_speech += 1
        names = tagged_speakers(par, known)
        distinct: List[str] = []
        for n in names:
            if not any(_same_person(n, d) for d in distinct):
                distinct.append(n)
        if not distinct:
            rep.unattributed += 1
        if len(distinct) > 1 or back_to_back(par):
            rep.mixed.append({"item": i + 1, "speakers": distinct,
                              "back_to_back": back_to_back(par), "text": par[:200]})
        # Paired by position, the plan's speaker means something only when
        # the scene has exactly one paragraph per plan item.
        aligned = len(paragraphs) == len(skeleton)
        want = (planned[i] if aligned and planned and i < len(planned) else "") or ""
        if want and distinct and not any(_same_person(want, d) for d in distinct):
            rep.wrong_speaker.append({"item": i + 1, "planned": want,
                                      "tagged": distinct, "text": par[:200]})
    return rep
