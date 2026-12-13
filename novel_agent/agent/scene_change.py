"""Did this scene change the story? A free check, gauge only (2026-12-11).

StoryDaemon writes down what each scene changed, with the scene id beside it:
deaths and losses, questions opened and closed, new goals, beliefs and items,
relationship shifts, beat checks. Until this module nothing read those records
together, so "a scene that changed nothing" could not be seen. This module
reads them for one scene and sorts what it finds into three groups:

- **checked**: a change a judge agreed with: a judged scene outcome that was
  decided (a win or a loss, with its quote found on the page; only when
  ``coherence.scene_outcome`` is on, see ``scene_outcome.py``), a character
  dead, missing or back, a place destroyed, cut off or restored (``agent/consequences.py``), a
  question closed (``agent/loop_closure.py``, when ``coherence.loop_closure``
  is on), every one of a beat's checks passing (contracts, off by default).
- **claimed**: a change only the fact extractor reports, which nothing checked:
  a new goal, belief or item, a relationship's status, a new open question,
  and a judged outcome that was only partly won or a reveal on its own.
- **ignored**: mood, physical state, a place's description, atmosphere or
  features. The extractor fills these in nearly every scene, so counting them
  would make every scene a change. They are not listed.

The verdict is ``moved`` with at least one checked change, ``maybe`` with only
claimed ones, ``still`` with neither. It is recorded per tick in
``memory/metrics.jsonl`` and read for a finished novel by ``novel changes``.
Nothing reads it to steer the story.

Limits, so the verdict is not over-read:
- Nothing records who won or lost a fight, argument or attempt, and items are
  only ever added, so a lost item is invisible.
- A relationship's history keeps its status, not its strength, so a change in
  strength alone is not seen.
- A new character is not counted: it is cast by the planner before the scene
  is written, not changed by the scene, and records carry no creation tick.

Pure: reads the project's JSON files directly (no MemoryManager, which would
create directories and backfill counters in a project it only inspects), no
model calls, never raises from ``scene_change``.
"""

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

MOVED, MAYBE, STILL = "moved", "maybe", "still"

# Character-record fields the extractor can add to that count as a claimed
# change. emotional_state and physical_state are replaced nearly every scene
# and are ignored.
_CLAIMED_CHARACTER_FIELDS = ("goals", "beliefs", "inventory")

_STATUS_WORDS = {"dead": "died", "missing": "went missing", "alive": "returned",
                 "destroyed": "was destroyed", "inaccessible": "was cut off",
                 "intact": "was restored"}


def _read_json(path: Path) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _entity_files(folder: Path) -> List[Dict[str, Any]]:
    if not folder.is_dir():
        return []
    records = []
    for path in sorted(folder.glob("*.json")):
        data = _read_json(path)
        if isinstance(data, dict):
            records.append(data)
    return records


def _name(record: Dict[str, Any]) -> str:
    """A readable name for a character or location record, else its id."""
    full = " ".join(p for p in (record.get("first_name"), record.get("family_name")) if p)
    return full or record.get("name") or record.get("id", "?")


def _added_items(value: Any) -> str:
    """The history line for a list field reads "added: ['x', 'y']"; give "x; y"."""
    text = str(value)
    if text.startswith("added: "):
        text = text[len("added: "):]
    try:
        import ast
        items = ast.literal_eval(text)
        if isinstance(items, list):
            return "; ".join(str(i) for i in items)
    except (ValueError, SyntaxError):
        pass
    return text


def load_records(project_dir) -> Dict[str, Any]:
    """Every record the check reads, loaded once (so a whole novel is one read)."""
    project_dir = Path(project_dir)
    memory = project_dir / "memory"
    loops = _read_json(memory / "open_loops.json") or {}
    relationships = _read_json(memory / "relationships.json") or {}
    outline = _read_json(project_dir / "plot_outline.json") or {}
    return {
        "characters": _entity_files(memory / "characters"),
        "locations": _entity_files(memory / "locations"),
        "loops": loops.get("loops", []) if isinstance(loops, dict) else [],
        "relationships": (relationships.get("relationships", [])
                          if isinstance(relationships, dict) else []),
        "beats": outline.get("beats", []) if isinstance(outline, dict) else [],
        "scenes": {r.get("id"): r for r in _entity_files(memory / "scenes") if r.get("id")},
    }


def _history_at(record: Dict[str, Any], scene_id: str) -> Iterable[Dict[str, Any]]:
    for entry in record.get("history") or []:
        if isinstance(entry, dict) and entry.get("scene_id") == scene_id:
            yield entry


def changes_in_scene(records: Dict[str, Any], scene_id: str,
                     closures_judged: bool = True) -> Dict[str, List[Dict[str, str]]]:
    """``{"checked": [...], "claimed": [...]}`` for one scene; each change is
    ``{"kind", "id", "detail"}``. ``closures_judged`` is False when
    ``coherence.loop_closure`` is off, so a closed question is the extractor's
    word alone and counts as claimed."""
    checked: List[Dict[str, str]] = []
    claimed: List[Dict[str, str]] = []

    # Characters: status changes are judged; goals, beliefs, items are not.
    for record in records.get("characters", []):
        for entry in _history_at(record, scene_id):
            changes = entry.get("changes") or {}
            if "status" in changes:
                word = _STATUS_WORDS.get(changes["status"], changes["status"])
                checked.append({"kind": "status", "id": record.get("id", ""),
                                "detail": f"{_name(record)} {word}"})
            for field in _CLAIMED_CHARACTER_FIELDS:
                if field in changes:
                    claimed.append({"kind": field, "id": record.get("id", ""),
                                    "detail": f"{_name(record)}: {_added_items(changes[field])}"})

    # Locations: only status changes count; description and atmosphere are ignored.
    for record in records.get("locations", []):
        for entry in _history_at(record, scene_id):
            changes = entry.get("changes") or {}
            if "status" in changes:
                word = _STATUS_WORDS.get(changes["status"], changes["status"])
                checked.append({"kind": "status", "id": record.get("id", ""),
                                "detail": f"{_name(record)} {word}"})

    # Questions. "expired" is the finale's sweep of what was left open, not an
    # answer on the page, so only "resolved" counts as closed.
    for loop in records.get("loops", []):
        if loop.get("status") == "resolved" and loop.get("resolved_in_scene") == scene_id:
            change = {"kind": "question_closed", "id": loop.get("id", ""),
                      "detail": loop.get("description", "")}
            (checked if closures_judged else claimed).append(change)
        if loop.get("created_in_scene") == scene_id:
            claimed.append({"kind": "question_opened", "id": loop.get("id", ""),
                            "detail": loop.get("description", "")})

    # Relationships: the history keeps the status a scene set, nothing else.
    for rel in records.get("relationships", []):
        for entry in _history_at(rel, scene_id):
            status = entry.get("status_change")
            if status:
                claimed.append({"kind": "relationship", "id": rel.get("id", ""),
                                "detail": f"{rel.get('character_a')}-{rel.get('character_b')}: {status}"})

    # Beat checks (contracts): every postcondition passed.
    for beat in records.get("beats", []):
        if beat.get("executed_in_scene") != scene_id:
            continue
        result = beat.get("contract_results") or {}
        if result.get("checked") and not result.get("failed"):
            checked.append({"kind": "beat_checks", "id": beat.get("id", ""),
                            "detail": f"{result['checked']} beat check(s) passed"})

    # The beat event check (agent/beat_event.py) is reported beside the
    # verdict, never counted in it: in the rehearsal the beats were small
    # steps (copy a passage, notice a mark), so "the beat happened" did not
    # mean the story moved, and counting it made 10 of 12 scenes "moved".

    # Judged scene outcome (agent/scene_outcome.py, coherence.scene_outcome):
    # only a decided win or loss with its quote on the page is checked. A
    # "part" or a reveal on its own is claimed: in the 2026-12-12 rehearsal
    # every scene had one or the other, so counting them made all 12 "moved".
    outcome = scene_outcome(records, scene_id)
    if outcome:
        kind = outcome.get("outcome")
        if kind in ("got", "lost", "part") and outcome.get("outcome_confirmed"):
            (checked if kind in ("got", "lost") else claimed).append(
                {"kind": f"outcome_{kind}", "id": scene_id, "detail": outcome.get("want", "")})
        if outcome.get("reveal") and outcome.get("reveal_confirmed"):
            claimed.append({"kind": "reveal", "id": scene_id, "detail": outcome["reveal"]})

    return {"checked": checked, "claimed": claimed}


def beat_event_at(records: Dict[str, Any], scene_id: str) -> Optional[str]:
    """The judged answer for the beat this scene carried out ("yes",
    "partly", "no"; "yes?"/"partly?" when the quote was not found), or None."""
    for beat in records.get("beats", []):
        if beat.get("executed_in_scene") != scene_id:
            continue
        check = beat.get("event_check") or {}
        if check.get("happened"):
            return check["happened"] + ("" if check.get("confirmed") else "?")
    return None


def scene_outcome(records: Dict[str, Any], scene_id: str) -> Optional[Dict[str, Any]]:
    """The judged outcome stored on the scene record, or None."""
    scene = (records.get("scenes") or {}).get(scene_id) or {}
    outcome = (scene.get("metadata") or {}).get("outcome")
    return outcome if isinstance(outcome, dict) else None


def stake_head(stake: str) -> str:
    """The head noun of a named stake: the last word, before any "of"
    ("the hidden notebook" and "the cipher notebook" give "notebook", "the map
    of the coast" gives "map"), lower case, possessive and plural s dropped.
    Empty when there is none."""
    text = (stake or "").lower().replace("\u2019", "'")
    text = text.split(" of ")[0]
    words = ["".join(ch for ch in raw if ch.isalpha() or ch == "'").strip("'")
             for raw in text.split()]
    words = [w for w in words if w]
    if not words:
        return ""
    word = words[-1]
    if word.endswith("'s"):
        word = word[:-2]
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return word


def same_stake(a: str, b: str) -> bool:
    """Two scenes are about the same thing when their named stakes (a few
    words each, from the scene-outcome judge) have the same head noun: "the
    cipher notebook" and "her brother's notebook" match; "the hidden
    notebook" and "the hidden note" do not (a shared adjective matched them
    when any shared word counted)."""
    head = stake_head(a)
    return bool(head) and head == stake_head(b)


def stake_runs(stakes: List[Optional[str]]) -> List[int]:
    """For stakes in scene order, how many scenes in a row (ending at each
    one) have been about the same thing: 1 for a new stake, 2 when it repeats
    the previous scene's, and so on. 0 where a scene has no named stake."""
    runs: List[int] = []
    previous: Optional[str] = None
    for stake in stakes:
        if not stake:
            runs.append(0)
            previous = None
            continue
        runs.append(runs[-1] + 1 if previous and runs[-1] and same_stake(previous, stake) else 1)
        previous = stake
    return runs


def _scenes_in_order(records: Dict[str, Any]) -> List[Dict[str, Any]]:
    scenes = list((records.get("scenes") or {}).values())
    scenes.sort(key=lambda r: (r.get("tick") if isinstance(r.get("tick"), int) else 10**9,
                               r.get("id", "")))
    return scenes


def stake_run_at(records: Dict[str, Any], scene_id: str) -> Optional[int]:
    """The same-stake run length ending at this scene, or None when the scene
    has no named stake."""
    ordered = _scenes_in_order(records)
    ids = [s.get("id") for s in ordered]
    if scene_id not in ids:
        return None
    outcomes = [(s.get("metadata") or {}).get("outcome") for s in ordered]
    stakes = [o.get("stake") if isinstance(o, dict) else None for o in outcomes]
    return stake_runs(stakes)[ids.index(scene_id)] or None


def verdict(changes: Dict[str, List[Dict[str, str]]]) -> str:
    if changes.get("checked"):
        return MOVED
    if changes.get("claimed"):
        return MAYBE
    return STILL


def scene_change(project_dir, scene_id: str, closures_judged: bool = True,
                 records: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The verdict and the changes behind it for one scene, or None on any
    failure (a gauge must never cost a tick)."""
    try:
        if records is None:
            records = load_records(project_dir)
        changes = changes_in_scene(records, scene_id, closures_judged)
        outcome = scene_outcome(records, scene_id)
        return {"verdict": verdict(changes), **changes,
                "outcome": outcome.get("outcome") if outcome else None,
                "want": outcome.get("want") if outcome else None,
                "stake": outcome.get("stake") if outcome else None,
                "stake_run": stake_run_at(records, scene_id),
                "beat_event": beat_event_at(records, scene_id)}
    except Exception:
        return None


def novel_changes(project_dir, closures_judged: bool = True) -> List[Dict[str, Any]]:
    """One entry per saved scene, in scene order: id, tick, title, verdict, changes."""
    project_dir = Path(project_dir)
    records = load_records(project_dir)
    rows = []
    for scene in _entity_files(project_dir / "memory" / "scenes"):
        scene_id = scene.get("id")
        if not scene_id:
            continue
        result = scene_change(project_dir, scene_id, closures_judged, records) or {
            "verdict": None, "checked": [], "claimed": [], "outcome": None,
            "want": None, "stake": None, "stake_run": None, "beat_event": None}
        rows.append({"scene_id": scene_id, "tick": scene.get("tick"),
                     "title": scene.get("title", ""), **result})
    rows.sort(key=lambda r: (r["tick"] if isinstance(r["tick"], int) else 10**9, r["scene_id"]))
    return rows
