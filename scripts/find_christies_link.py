"""Find which link's select-link hourly volumes match Christies 4a chart."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

FB = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\flowbundle_PM_opt4a.json")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
OPT4A = [1072, 1004, 922, 846, 754]  # 2pm..6pm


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
        no = int(parts[0])
        links = [int(x) for x in parts[3].split(",") if x.strip()]
        edges[no] = links
    return edges


def main():
    fb = json.loads(FB.read_text(encoding="utf-8"))
    print("parkingLots sample", list(fb.get("parkingLots", {}).items())[:5] if isinstance(fb.get("parkingLots"), dict) else fb.get("parkingLots")[:3])
    print("hourOffset", fb.get("hourOffset"))
    weg = parse_weg_edges(WEG)

    # Precompute path link sets
    path_data = []
    for p in fb["paths"]:
        links = set()
        for eno in p["edges"]:
            for L in weg.get(int(eno), []):
                links.add(L)
        path_data.append((p, links))

    # Aggregate volume per link per 15-min
    link_vols = defaultdict(lambda: [0.0] * 24)
    for p, links in path_data:
        for L in links:
            arr = link_vols[L]
            for i, v in enumerate(p["vols"]):
                arr[i] += v

    def hourly_2_to_6(arr):
        # intervals: 0-3 = 1pm, 4-7=2pm, ... with hourOffset 13
        out = []
        for clock in range(14, 19):  # 14=2pm .. 18=6pm
            # interval start index: (clock - hourOffset)*4
            base = (clock - 13) * 4
            out.append(sum(arr[base : base + 4]))
        return out

    scored = []
    for L, arr in link_vols.items():
        h = hourly_2_to_6(arr)
        # compare to OPT4A
        err = sum(abs(h[i] - OPT4A[i]) for i in range(5))
        scored.append((err, L, h, sum(h)))

    scored.sort()
    print("\nBest matching links to Opt4a Christies chart:")
    for err, L, h, tot in scored[:20]:
        print(f"  link {L}: hourly={[round(x) for x in h]} err={err:.0f} total={tot:.0f}")

    # Also check edges near nodes 8/9/81 from screenshot - parking lot mapping
    lots = fb.get("parkingLots", {})
    print("\nparkingLots type", type(lots), "n", len(lots) if hasattr(lots, "__len__") else "?")
    if isinstance(lots, dict):
        for z in [8, 9, 10, 81, 82, 83, 85, 86, 91, 92, 93, 94, 100045]:
            if str(z) in lots or z in lots:
                print(" ", z, lots.get(str(z), lots.get(z)))
    elif isinstance(lots, list):
        for item in lots[:5]:
            print(" sample", item)
        # find zones
        for item in lots:
            z = item.get("zone") if isinstance(item, dict) else None
            if z in {8, 9, 10, 81, 100045}:
                print(" ", item)


if __name__ == "__main__":
    main()
