#!/usr/bin/env python3
"""Pick a real culture's names for a novel and write them as a list to cut down.

The lists are world-building's hand-written real names with etymologies
(novel_agent/data/names/realnames.json). Every option picks names IN; the file
this writes holds the exact names, one a line with its etymology, and deleting
a line takes that name off the list. Pass the file to ``novel new
--names-file``, or paste its names: block into a novel's config.yaml.

    python scripts/real_names_list.py --culture english --layer middle --choices
    python scripts/real_names_list.py --culture english --layer middle \\
        --select "origin=germanic,greek,romance" --select-surnames "kind=occupational" --out names.yaml

Free: no model is called.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from novel_agent.tools import real_names  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "novel_agent" / "data" / "names"


def choices(data, culture, layer):
    """What each field can pick, with how many women's, men's and surnames each leaves."""
    given, surnames = real_names.select_names(culture, layer, None, None, set())
    print(f"{culture['name']}{', layer ' + layer if layer else ''}.")
    for r in culture.get("regions") or []:
        print(f"  --region {r['id']:<12} {r['name']}")
    for field, key in (("origin", "originFamilies"), ("origin", "origins"), ("via", "viaFamilies"), ("via", "via")):
        tally = Counter()
        for n in given:
            for v in set(n[key]):
                tally[(v, n["gender"])] += 1
        for n in surnames:
            for v in set(n[key]):
                tally[(v, "surname")] += 1
        values = sorted({v for v, _ in tally})
        if values:
            label = "family" if "amilies" in key or key == "viaFamilies" else "language"
            print(f"\n{field}= ({label})")
            for v in values:
                print(f"  {v:<18} {tally[(v, 'female')] + tally[(v, 'unisex')]:>3} women {tally[(v, 'male')] + tally[(v, 'unisex')]:>3} men"
                      f" {tally[(v, 'surname')]:>3} surnames")
    tags = Counter(s for n in given for s in n.get("sources", []))
    print("\nsource= (given names, recorded by hand)")
    for t, k in sorted(tags.items()):
        print(f"  {t:<18} {k:>3} names   {data['sourceTags'][t]}")
    kinds = Counter(n["kind"] for n in surnames)
    if kinds:
        print("\nkind= (surnames)")
        for t, k in sorted(kinds.items()):
            print(f"  {t:<18} {k:>3} surnames")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--culture", required=True)
    ap.add_argument("--layer")
    ap.add_argument("--region", help="a region's spelling, e.g. turkey for --culture arabic (see --choices)")
    ap.add_argument("--select", help='given names, e.g. "origin=germanic;source=saint"')
    ap.add_argument("--select-surnames", help='surnames, e.g. "kind=occupational,locative"')
    ap.add_argument("--query", help='given names by a query, e.g. "origin = slavic AND NOT source IN (bible, saint)"')
    ap.add_argument("--query-surnames", help='surnames by a query, e.g. "kind = occupational OR name IN (Hill, Atwood)"')
    ap.add_argument("--choices", action="store_true", help="list what each field can pick, then stop")
    ap.add_argument("--out", help="write the names: block here (default: print it)")
    args = ap.parse_args()

    data = real_names.load_real_names(DATA)
    cultures = {c["id"]: c for c in data["cultures"]}
    if args.culture not in cultures:
        sys.exit(f"no culture {args.culture!r}; choose one of {', '.join(cultures)}")
    culture = cultures[args.culture]
    layers = [l["id"] for l in culture.get("layers") or []]
    if args.layer and args.layer not in layers:
        sys.exit(f"{args.culture} has {'layers ' + ', '.join(layers) if layers else 'no layers'}")
    regions = [r["id"] for r in culture.get("regions") or []]
    if args.region and args.region not in regions:
        sys.exit(f"{args.culture} has {'regions ' + ', '.join(regions) if regions else 'no regional spellings recorded'}")
    if args.choices:
        choices(data, culture, args.layer)
        return
    try:
        gc = real_names.parse_criteria(args.select, "given", data) if args.select else None
        sc = real_names.parse_criteria(args.select_surnames, "surnames", data) if args.select_surnames else None
    except ValueError as e:
        sys.exit(str(e))
    families = {f["id"] for f in data["families"]}
    if (args.query or args.query_surnames) and (gc or sc):
        sys.exit("give --select or --query, not both")
    if args.query or args.query_surnames:
        try:
            gq = sq = None
            if args.query:
                gq = real_names.parse_query(args.query, "given")
                real_names.check_query(gq, "given", culture, data)
            if args.query_surnames:
                sq = real_names.parse_query(args.query_surnames, "surnames")
                real_names.check_query(sq, "surnames", culture, data)
        except ValueError as e:
            sys.exit(f"query: {e}")
        given, surnames = real_names.query_names(culture, args.layer, gq, sq)
    else:
        given, surnames = real_names.select_names(culture, args.layer, gc, sc, families)
    text = real_names.allow_list_yaml(data, args.culture, args.layer, given, surnames, args.region)
    # Check the list now, so a choice too narrow to name a cast is found before a novel uses it.
    try:
        real_names.build_real_bank(f"real:{args.culture}", data, {
            **({"layer": args.layer} if args.layer else {}),
            **({"region": args.region} if args.region else {}),
            "allow": {"given": [n["name"] for n in given], "surnames": [n["name"] for n in surnames]},
        })
    except ValueError as e:
        print(f"warning: {e}", file=sys.stderr)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {len(given)} given names and {len(surnames)} surnames to {args.out}; "
              f"delete the lines you do not want, then pass it to novel new --names-file", file=sys.stderr)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
