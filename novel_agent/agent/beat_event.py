"""Did the planned event happen on the page? A judged gauge (2026-12-12).

In plot-first mode a beat is marked complete when the planner says it wrote
that beat ("trusted_planner"), or when the scene reads like the beat by
embedding similarity. Neither looks for the event itself. The release
rehearsal of 2026-12-12 showed what that costs: the beat "The landing party
reaches the basalt shelf at low water" was marked complete on a scene that
never leaves the chart table (the crew only plans the landing), and the next
beat jumped "weeks later", so the landing was never written.

After the beat check, one judge call reads the scene and the beat's sentence
and answers whether the event happens in the scene: ``yes``, ``partly`` or
``no``. Planning, preparing, ordering, intending or talking about it is not it
happening. A ``yes`` or ``partly`` must quote the sentence where it happens,
and Python checks the quote against the scene (``consequences.evidence_in_scene``,
the same check deaths use); an answer whose quote is not on the page is kept
but marked unconfirmed.

Gauge only: the answer is stored on the beat (``event_check``) beside its
``status`` and ``verification_method``, and nothing reads it to decide
anything; a beat completes or stays pending exactly as before. Gated by
``coherence.beat_event_check`` (default off, one call per beat scene). Never
raises.
"""

import json
import logging
from typing import Any, Dict, Optional

from .consequences import evidence_in_scene
from .llm_budget import generate_json, reasoning_headroom

logger = logging.getLogger(__name__)

ANSWERS = ("yes", "partly", "no")

PROMPT = """A scene of a novel was written to carry out this planned event:

EVENT: {event}

Read the scene and say whether the event actually happens in it.
- "yes": the event happens on the page.
- "partly": some of it happens, but not all (say what is missing).
- "no": it does not happen. Planning it, preparing for it, ordering it, intending it, fearing it or talking about it is not it happening, and neither is a summary saying it will happen later.
Judge the event exactly as written. If the event is itself an order, a plan, a warning or a decision (for example "the captain orders the boat readied"), then that order, plan, warning or decision being made on the page is the event happening; do not ask for what it leads to.

For "yes" or "partly", quote, word for word from the scene, the ONE sentence where it happens. Empty string for "no".

Reply with JSON only:
{{"happened": "yes|partly|no", "quote": "...", "missing": "what did not happen, or empty"}}

SCENE:
{scene}
"""


def enabled(config) -> bool:
    try:
        return bool(config.get('coherence.beat_event_check', False))
    except Exception:
        return False


def parse_answer(response: Optional[str]) -> Optional[Dict[str, Any]]:
    """The judge's JSON, normalised; None when unreadable or the answer is not
    one of ANSWERS."""
    if not response or "{" not in response or "}" not in response:
        return None
    try:
        data = json.loads(response[response.index("{"): response.rindex("}") + 1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    happened = str(data.get("happened", "")).strip().lower()
    if happened not in ANSWERS:
        return None
    return {
        "happened": happened,
        "quote": "" if happened == "no" else str(data.get("quote") or "").strip(),
        "missing": str(data.get("missing") or "").strip(),
    }


def confirm(answer: Dict[str, Any], scene_text: str) -> Dict[str, Any]:
    """Add whether the quote is on the page. A "no" needs no quote and is
    always taken as given."""
    result = dict(answer)
    if result["happened"] == "no":
        result["confirmed"] = True
    else:
        result["confirmed"] = bool(result["quote"]
                                   and evidence_in_scene(result["quote"], scene_text))
    return result


def judge_beat_event(llm, scene_text: str, event: str, config) -> Optional[Dict[str, Any]]:
    """One judge call; the confirmed answer, or None on any failure."""
    if llm is None or not scene_text or not scene_text.strip() or not (event or "").strip():
        return None
    try:
        answer_tokens = int(config.get('coherence.beat_event_max_tokens', 300) or 300)
        prompt = PROMPT.format(event=event.strip(), scene=scene_text)
        response = generate_json(llm, prompt, answer_tokens + reasoning_headroom(config),
                                 "beat event")
        answer = parse_answer(response)
        if answer is None:
            logger.warning("Beat event check: unreadable judge reply")
            return None
        return confirm(answer, scene_text)
    except Exception as e:
        logger.warning(f"Beat event check skipped: {e}")
        return None


def happened(check: Optional[Dict[str, Any]]) -> bool:
    """True only for a confirmed "yes"."""
    return bool(isinstance(check, dict) and check.get("happened") == "yes"
                and check.get("confirmed"))
