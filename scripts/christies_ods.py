"""Identify OD pairs for Christies inbound (link 2482) and compare to chart."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

FB = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\flowbundle_PM_opt4a.json")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
ZONES = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data")

OPT4A = [1072, 1004, 922, 846, 754]
OPT3C = [970, 924, 844, 800, 686]


def parse_weg_edges(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    edges = {}
    in_edge = False
    for line in text.splitlines():
        if line.startswith("$EDGE:"):
            in_edge = True
            continue
        if not in_edge:
            continue
        if line.startswith("$"):
            break
        if not line.strip() or line.startswith("*"):
            continue
        parts = line.split(";")
        if len(parts) < 4:
            continue
        edges[int(parts[0])] = [int(x) for x in parts[3].split(",") if x.strip()]
    return edges


def main():
    fb = json.loads(FB.read_text(encoding="utf-8"))
    weg = parse_weg_edges(WEG)
    lots = fb["parkingLots"]
    print("n parkingLots", len(lots), "first20", lots[:20])

    # Load zone-lot mapping if present
    for cand in sorted(ZONES.glob("*Zones*")) + sorted(ZONES.glob("*Lot*")):
        print("data file", cand.name)

    # Paths via 2482
    ods = Counter()
    origin_vols = Counter()
    dest_vols = Counter()
    hour = [0.0] * 24
    od_hour = defaultdict(lambda: [0.0] * 24)

    for p in fb["paths"]:
        links = set()
        for eno in p["edges"]:
            links.update(weg.get(int(eno), []))
        if 2482 not in links:
            continue
        o, d = p["from"], p["to"]
        ods[(o, d)] += sum(p["vols"])
        origin_vols[o] += sum(p["vols"])
        dest_vols[d] += sum(p["vols"])
        for i, v in enumerate(p["vols"]):
            hour[i] += v
            od_hour[(o, d)][i] += v

    def h246(arr):
        return [sum(arr[(h - 13) * 4 : (h - 13) * 4 + 4]) for h in range(14, 19)]

    print("via 2482 hourly 2-6:", [round(x) for x in h246(hour)])
    print("opt4a chart:", OPT4A)
    print("opt3c chart:", OPT3C)
    print("n OD pairs", len(ods))
    print("top origins:", origin_vols.most_common(20))
    print("top dests:", dest_vols.most_common(15))
    print("top ODs:", ods.most_common(25))

    # Screenshot zones as parking lots?
    shot = {8, 9, 81, 82, 83, 85, 86, 91, 92, 93, 94, 100045, 10}
    print("\nscreenshot IDs present as from:", sorted(o for o in origin_vols if o in shot))
    print("screenshot IDs present as to:", sorted(d for d in dest_vols if d in shot))
    print("screenshot IDs in parkingLots list:", sorted(x for x in lots if x in shot))

    # If screenshot labels are zones, find Zones_Lots mapping
    for f in ZONES.glob("Zones_Lots*.txt"):
        print("\nreading", f.name)
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()[:5]
        print(" header", lines[:3])


if __name__ == "__main__":
    main()
