"""Changes command: did each scene change the story? (agent/scene_change.py).

Read-only and free: reads the novel's saved records, makes no model calls.
"""
import json
from pathlib import Path
from typing import Any, Dict, List

_MARK = {"moved": "moved", "maybe": "maybe", "still": "STILL", None: "?"}


def get_changes_info(project_dir: Path, closures_judged: bool = True) -> Dict[str, Any]:
    from ...agent.scene_change import novel_changes
    rows = novel_changes(project_dir, closures_judged=closures_judged)
    counts: Dict[str, int] = {"moved": 0, "maybe": 0, "still": 0}
    endings: Dict[str, int] = {}
    events: Dict[str, int] = {}
    longest_run = 0
    stakes: Dict[str, int] = {}
    for row in rows:
        if row.get("stake"):
            from ...agent.scene_change import stake_head
            head = stake_head(row["stake"])
            if head:
                stakes[head] = stakes.get(head, 0) + 1
        if row.get("beat_event"):
            events[row["beat_event"]] = events.get(row["beat_event"], 0) + 1
        longest_run = max(longest_run, row.get("stake_run") or 0)
        if row.get("verdict") in counts:
            counts[row["verdict"]] += 1
        if row.get("outcome"):
            endings[row["outcome"]] = endings.get(row["outcome"], 0) + 1
    return {"project_dir": str(project_dir), "scenes": rows, "counts": counts,
            "endings": endings, "beat_events": events, "longest_stake_run": longest_run,
            "stakes": stakes,
            "closures_judged": closures_judged}


def display_changes(info: Dict[str, Any], verbose: bool = False) -> None:
    rows: List[Dict[str, Any]] = info["scenes"]
    if not rows:
        print("No scenes saved yet.")
        return
    print("Did each scene change the story?")
    print("  moved = a judge agreed (a death or loss, a question closed, beat checks passed,")
    print("          a scene ending won or lost)")
    print("  maybe = not checked (new goal, belief, item, relationship, question;")
    print("          an ending only partly won, a reveal on its own)")
    print("  STILL = nothing but mood or description changed")
    print("  ending = judged outcome for the main character (got, lost, part, no_attempt),")
    print("           only when coherence.scene_outcome is on; \"same stake xN\" = N scenes")
    print("           in a row about the same thing (the judge names it per scene)")
    print("  event = did the beat's planned event happen (yes, partly, no; ? = quote")
    print("          not found), only when coherence.beat_event_check is on")
    if not info.get("closures_judged", True):
        print("  (coherence.loop_closure is off, so closed questions count as maybe)")
    print()
    for row in rows:
        tick = row.get("tick")
        tick_text = f"{tick:>3}" if isinstance(tick, int) else "  ?"
        checked, claimed = row.get("checked") or [], row.get("claimed") or []
        outcome = f"  ending: {row['outcome']}" if row.get("outcome") else ""
        if (row.get("stake_run") or 0) > 1:
            outcome += f" (same stake x{row['stake_run']})"
        if row.get("beat_event"):
            outcome += f"  event: {row['beat_event']}"
        print(f"{tick_text}  {row['scene_id']}  {_MARK.get(row.get('verdict'), '?'):<5}  "
              f"checked {len(checked)}, claimed {len(claimed)}{outcome}  {row.get('title', '')}")
        if verbose:
            if row.get("want"):
                print(f"         want: {row['want']}")
            if row.get("stake"):
                print(f"         at stake: {row['stake']}")
            for change in checked:
                print(f"         + {change['kind']}: {change['detail']}")
            for change in claimed:
                print(f"         ~ {change['kind']}: {change['detail']}")
    counts = info["counts"]
    print()
    print(f"{len(rows)} scenes: {counts['moved']} moved, {counts['maybe']} maybe, "
          f"{counts['still']} still")
    endings = info.get("endings") or {}
    if endings:
        order = ("got", "lost", "part", "no_attempt")
        print("Scene endings (judged): " + ", ".join(
            f"{endings[k]} {k}" for k in order if endings.get(k)))
    if info.get("longest_stake_run", 0) > 1:
        print(f"Longest run of scenes about the same thing: {info['longest_stake_run']}")
    stakes = info.get("stakes") or {}
    if stakes:
        top = max(stakes, key=lambda k: stakes[k])
        print(f"Most often at stake: {top}, in {stakes[top]} of {len(rows)} scenes")
    events = info.get("beat_events") or {}
    if events:
        order = ("yes", "yes?", "partly", "partly?", "no")
        print("Beat events on the page (judged): " + ", ".join(
            f"{events[k]} {k}" for k in order if events.get(k)))


def display_changes_json(info: Dict[str, Any]) -> None:
    print(json.dumps(info, indent=2, ensure_ascii=False))
