"""Who won or lost in this scene? A judged gauge (2026-12-11, step 1 of the
decided-scenes plan).

The free scene-change check (``scene_change.py``) can only trust changes a
judge confirmed, and in a scene of talk, searching or hiding none happen. The
first real run (gpt-5.4-mini, 8 scenes) showed the deeper pattern: every scene
ended half-done, while 8 chapters of Pride and Prejudice ended decided (3 won,
4 lost, 1 part). So after each scene one judge call records:

- ``want``: what the main character was trying to get, stop or find out;
- ``outcome``: ``got`` | ``lost`` | ``part`` | ``no_attempt``, with the one
  sentence where it was decided;
- ``stake``: the one thing the want is about, in a few words (2026-12-13).
  The judge sees no other scene, so nothing anchors it; ``scene_change``
  counts how many scenes in a row name the same thing. Asking "same want as
  last scene?" was tried first and failed: shown the previous want, the
  judge copied it into the next seven scenes.
- ``reveal``: something a character learned that changes what they do next and
  that the reader did not know, with the sentence where it comes out.

Python checks each quote against the scene (``consequences.evidence_in_scene``,
the same check deaths use); an answer whose quote is not on the page is kept
but marked unconfirmed, and only confirmed answers count in the scene-change
verdict. The judge sees the scene and the main character's name, never the
plan, so it cannot simply confirm what was intended.

Gauge only: recorded on the scene record (``metadata["outcome"]``) and in
metrics, read by nothing. Gated by ``coherence.scene_outcome`` (default off,
since it costs one call per scene). Never raises.
"""

import json
import logging
from typing import Any, Dict, Optional

from .consequences import evidence_in_scene
from .llm_budget import generate_json, reasoning_headroom

logger = logging.getLogger(__name__)

OUTCOMES = ("got", "lost", "part", "no_attempt")
DECIDED = ("got", "lost")

PROMPT = """Read this scene from a novel and answer four questions about it.

The main character is {pov}.

1. WANT: what was {pov} trying to get, stop or find out in this scene? One short line, taken from what the scene shows. Do not guess at plans beyond this scene.
2. OUTCOME: by the end of the scene, did {pov} get it, lose it (fail, or have it taken away), or get only part of it? Many scenes are only setup or travel with no real attempt, and saying so is a correct answer.
   Answer one of: got, lost, part, no_attempt.
   Then quote, word for word from the scene, the ONE sentence where the attempt succeeded or failed: the moment it was decided, not a sentence describing the want. Empty string for no_attempt.
3. REVEAL: did a character learn something in this scene that changes what they will do next, and that the reader also did not know before this scene? If yes, state the fact in one line and quote, word for word, the sentence where it comes out. If no, answer "none" and an empty quote.

4. STAKE: name the one thing at stake in this scene, the person, object, place or secret that the want is about, in one to three plain words (for example "the ledger", "her brother", "the harbour"). Name the thing itself, not an action.

Reply with JSON only:
{{"want": "...", "outcome": "got|lost|part|no_attempt", "outcome_quote": "...", "reveal": "... or none", "reveal_quote": "...", "stake": "..."}}

SCENE:
{scene}
"""


def enabled(config) -> bool:
    try:
        return bool(config.get('coherence.scene_outcome', False))
    except Exception:
        return False


def parse_answer(response: Optional[str]) -> Optional[Dict[str, Any]]:
    """The judge's JSON, normalised; None when unreadable or the outcome is
    not one of OUTCOMES."""
    if not response or "{" not in response or "}" not in response:
        return None
    try:
        data = json.loads(response[response.index("{"): response.rindex("}") + 1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    outcome = str(data.get("outcome", "")).strip().lower()
    if outcome not in OUTCOMES:
        return None
    reveal = str(data.get("reveal") or "").strip()
    if reveal.lower() in ("", "none", "no", "n/a"):
        reveal = ""
    return {
        "want": str(data.get("want") or "").strip(),
        "stake": str(data.get("stake") or "").strip(),
        "outcome": outcome,
        "outcome_quote": "" if outcome == "no_attempt" else str(data.get("outcome_quote") or "").strip(),
        "reveal": reveal,
        "reveal_quote": str(data.get("reveal_quote") or "").strip() if reveal else "",
    }


def confirm(answer: Dict[str, Any], scene_text: str) -> Dict[str, Any]:
    """Add whether each quote is on the page. A got/lost/part outcome or a
    reveal counts only when its quote is."""
    result = dict(answer)
    result["outcome_confirmed"] = bool(
        result["outcome"] != "no_attempt" and result["outcome_quote"]
        and evidence_in_scene(result["outcome_quote"], scene_text))
    result["reveal_confirmed"] = bool(
        result["reveal"] and result["reveal_quote"]
        and evidence_in_scene(result["reveal_quote"], scene_text))
    return result


def judge_scene_outcome(llm, scene_text: str, pov_name: str, config) -> Optional[Dict[str, Any]]:
    """One judge call; the confirmed answer, or None on any failure."""
    if llm is None or not scene_text or not scene_text.strip():
        return None
    try:
        answer_tokens = int(config.get('coherence.scene_outcome_max_tokens', 300) or 300)
        prompt = PROMPT.format(pov=pov_name or "the point-of-view character", scene=scene_text)
        response = generate_json(llm, prompt, answer_tokens + reasoning_headroom(config),
                                 "scene outcome")
        answer = parse_answer(response)
        if answer is None:
            logger.warning("Scene outcome: unreadable judge reply")
            return None
        result = confirm(answer, scene_text)
        result["pov"] = pov_name
        return result
    except Exception as e:
        logger.warning(f"Scene outcome skipped: {e}")
        return None


def record_on_scene(memory, scene_id: str, outcome: Dict[str, Any]) -> bool:
    """Store the answer under the scene record's ``metadata["outcome"]``."""
    try:
        scene = memory.load_scene(scene_id)
        if scene is None:
            return False
        if not isinstance(scene.metadata, dict):
            scene.metadata = {}
        scene.metadata["outcome"] = outcome
        memory.save_scene(scene)
        return True
    except Exception as e:
        logger.warning(f"Scene outcome not saved: {e}")
        return False
