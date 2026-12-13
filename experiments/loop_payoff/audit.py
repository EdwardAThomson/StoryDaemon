#!/usr/bin/env python3
"""Read a finished run's open-question record and, optionally, re-check old
questions against every later scene with the same one-question judge.

    venv/bin/python experiments/loop_payoff/audit.py work/dsl/<run> [--judge MODEL]

Without --judge it is free: it reports from metrics.jsonl and the ledger. With
--judge (an OpenRouter upstream id), every question that was ever overdue is
judged against each scene written after it became overdue, so a run without
the push gets the same chance of being credited with a silent answer as a run
with it. Prints a markdown summary.
"""

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--judge", help="OpenRouter upstream id for the re-check")
    args = ap.parse_args()
    project = Path(args.project)

    from novel_agent.configs.config import Config
    from novel_agent.memory.manager import MemoryManager
    from novel_agent.agent.loop_aging import horizon_of, birth_tick

    records = [json.loads(l) for l in (project / "memory" / "metrics.jsonl").read_text().splitlines() if l.strip()]
    memory = MemoryManager(project)
    loops = memory.load_open_loops()
    by_id = {l.id: l for l in loops}
    ticks = len(records)

    resolved = [l for l in loops if l.status == "resolved"]
    expired = [l for l in loops if l.status == "expired"]
    horizons = {}
    for l in loops:
        horizons[horizon_of(l)] = horizons.get(horizon_of(l), 0) + 1

    ever_overdue = {}
    for r in records:
        for lid in r.get("loop_overdue_ids") or []:
            ever_overdue.setdefault(lid, r["tick"])
    shown_old = [r.get("loop_shown_oldest_age") for r in records]
    unshown_old = [r.get("loop_unshown_oldest_age") for r in records]
    pushed = [(r["tick"], r.get("loop_payoff_pushed"), r.get("loop_payoff_answered")) for r in records
              if r.get("loop_payoff_pushed")]

    print(f"# {project.name}\n")
    print(f"- Ticks: {ticks}")
    print(f"- Questions opened: {len(loops)} (by kind: {horizons})")
    print(f"- Answered (judged): {len(resolved)} = {100 * len(resolved) / max(len(loops), 1):.0f}%")
    arc = [l for l in loops if horizon_of(l) == "arc"]
    arc_res = [l for l in arc if l.status == "resolved"]
    print(f"- Part-of-book questions answered: {len(arc_res)} of {len(arc)}")
    print(f"- Still open or expired at the end: {len(loops) - len(resolved)}")
    print(f"- Ever overdue: {len(ever_overdue)}; answered: "
          f"{sum(1 for i in ever_overdue if by_id.get(i) and by_id[i].status == 'resolved')}")
    print(f"- Overdue count per tick: {[r.get('loop_overdue_total') for r in records]}")
    print(f"- Oldest question shown to planner, per tick: {shown_old}")
    print(f"- Oldest question NOT shown, per tick:       {unshown_old}")
    if pushed:
        print("- Pushed / answered per tick:")
        for t, p, a in pushed:
            print(f"  - tick {t}: pushed {p}, answered {a}")
    print("\n## Answered questions\n")
    for l in resolved:
        print(f"- {l.id} (born tick {birth_tick(l)}, closed {l.resolved_in_scene}): {l.description}\n"
              f"  - {getattr(l, 'resolution_summary', '') or ''}")
    print("\n## Questions that went overdue\n")
    for lid, t in ever_overdue.items():
        l = by_id.get(lid)
        if l:
            print(f"- {lid} overdue from tick {t}, {l.status}: {l.description}")

    if args.judge:
        from llm_backends.multi_provider_llm import MultiProviderInterface
        from novel_agent.agent.loop_closure import judge_loop_resolution
        llm = MultiProviderInterface(model=f"openrouter:{args.judge}")
        cfg = Config()
        print("\n## Re-check: was an overdue question answered in any later scene?\n")
        hits = 0
        for lid, t in ever_overdue.items():
            l = by_id.get(lid)
            if not l:
                continue
            found = None
            for tick in range(t, ticks):
                scene = memory.load_scene(f"S{tick:03d}")
                if not scene:
                    continue
                text = (project / "scenes" / f"scene_{tick:03d}.md").read_text()
                v = judge_loop_resolution(llm, l.description, text, cfg)
                if v and v.get("resolved"):
                    found = (tick, v.get("reason"))
                    break
            hits += bool(found)
            print(f"- {lid}: {'answered in S%03d: %s' % found if found else 'never answered'}")
        print(f"\nRe-check total: {hits} of {len(ever_overdue)} overdue questions answered somewhere.")


if __name__ == "__main__":
    main()
