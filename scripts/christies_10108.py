"""Analyze Christies IB on-ramp link 10108 paths + trax OD demand."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

TRAX = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
FB = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\flowbundle_PM_opt4a.json")
ZONES = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\Zones_Lots_PM_opt4a.txt")

RAMP = 10108
SHOT_ORIGINS = {8, 9, 81, 82, 83, 85, 86, 91, 92, 93, 94, 100045}
SHOT_DEST = 10
OPT4A = [1072, 1004, 922, 846, 754]
OPT3C = [970, 924, 844, 800, 686]


def load_zone_lots(path: Path):
    lot_to_zone, zone_to_lots = {}, defaultdict(set)
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("$"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        try:
            lot, zone = int(parts[0]), int(parts[6])
        except ValueError:
            continue
        lot_to_zone[lot] = zone
        zone_to_lots[zone].add(lot)
    return lot_to_zone, zone_to_lots


def parse_weg(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    edges, paths = {}, []
    mode = None
    path_header = None
    for line in text.splitlines():
        if line.startswith("$EDGE:"):
            mode = "edge"
            continue
        if line.startswith("$PATH:"):
            mode = "path"
            path_header = line
            print("PATH header:", line[:300])
            continue
        if line.startswith("$"):
            mode = None
            continue
        if not line.strip() or line.startswith("*"):
            continue
        if mode == "edge":
            parts = line.split(";")
            if len(parts) >= 4:
                edges[int(parts[0])] = [int(x) for x in parts[3].split(",") if x.strip()]
        elif mode == "path":
            parts = line.split(";")
            if len(parts) < 4:
                continue
            try:
                # Guess columns from typical Vissim: NO;ORIGPARKINGLOT;DESTPARKINGLOT;EDGESEQ
                o, d = int(parts[1]), int(parts[2])
                seq = [int(x) for x in parts[3].split(",") if x.strip()]
            except ValueError:
                continue
            paths.append((o, d, seq, parts[0]))
    return edges, paths


def main():
    lot_to_zone, zone_to_lots = load_zone_lots(ZONES)
    edges, paths = parse_weg(WEG)
    print(f"edges={len(edges)} paths={len(paths)}")
    print(f"link {RAMP} in edges:", [e for e, ls in edges.items() if RAMP in ls][:20])

    ramp_paths = []
    for o, d, seq, no in paths:
        links = []
        for e in seq:
            links.extend(edges.get(e, []))
        if RAMP in links:
            ramp_paths.append((o, d, lot_to_zone.get(o), lot_to_zone.get(d), seq))

    print(f"paths via {RAMP}: {len(ramp_paths)}")
    print("zone ODs:", Counter((oz, dz) for *_, oz, dz, __ in [(a,b,c,d,e) for a,b,c,d,e in [(o,d,oz,dz,s) for o,d,oz,dz,s in ramp_paths]]).most_common(40))
    # simpler:
    zc = Counter((oz, dz) for o, d, oz, dz, s in ramp_paths)
    print("zone OD path counts:", zc.most_common(40))
    lc = Counter((o, d) for o, d, oz, dz, s in ramp_paths)
    print("lot OD path counts:", lc.most_common(40))
    print("origin zones:", Counter(oz for o,d,oz,dz,s in ramp_paths).most_common(30))
    print("dest zones:", Counter(dz for o,d,oz,dz,s in ramp_paths).most_common(20))

    # Flowbundle volumes via 10108
    fb = json.loads(FB.read_text(encoding="utf-8"))
    hour = [0.0] * 24
    od_hour = defaultdict(lambda: [0.0] * 24)
    od_tot = Counter()
    zone_hour = defaultdict(lambda: [0.0] * 24)
    for p in fb["paths"]:
        links = set()
        for eno in p["edges"]:
            links.update(edges.get(int(eno), []))
        if RAMP not in links:
            continue
        o, d = p["from"], p["to"]
        oz, dz = lot_to_zone.get(o), lot_to_zone.get(d)
        od_tot[(oz, dz)] += sum(p["vols"])
        for i, v in enumerate(p["vols"]):
            hour[i] += v
            od_hour[(o, d)][i] += v
            zone_hour[(oz, dz)][i] += v

    def h246(arr):
        return [sum(arr[(h - 13) * 4 : (h - 13) * 4 + 4]) for h in range(14, 19)]

    print("\nALL via 10108 hourly 2-6pm:", [round(x) for x in h246(hour)], "chart4a", OPT4A, "chart3c", OPT3C)

    # Filter screenshot origins -> dest 10
    shot_hour = [0.0] * 24
    for (oz, dz), arr in zone_hour.items():
        if oz in SHOT_ORIGINS and dz == SHOT_DEST:
            for i, v in enumerate(arr):
                shot_hour[i] += v
    print("screenshot origins->10 via 10108:", [round(x) for x in h246(shot_hour)])

    # All to dest 10 via ramp
    to10 = [0.0] * 24
    for (oz, dz), arr in zone_hour.items():
        if dz == SHOT_DEST:
            for i, v in enumerate(arr):
                to10[i] += v
    print("all->zone10 via 10108:", [round(x) for x in h246(to10)])
    print("top zone ODs by vol:", od_tot.most_common(25))

    # Trax: sum zone ODs for screenshot->10 and for all ODs using ramp
    text = TRAX.read_text(encoding="utf-8", errors="replace")
    # Build set of zone ODs that use ramp
    ramp_zone_ods = {(oz, dz) for o, d, oz, dz, s in ramp_paths if oz is not None and dz is not None}
    shot_ods = {(z, SHOT_DEST) for z in SHOT_ORIGINS}
    print(f"\nramp zone ODs: {len(ramp_zone_ods)}")
    print(f"intersection with shot->10: {ramp_zone_ods & shot_ods}")
    print(f"ramp ODs with dest 10: {sorted(x for x in ramp_zone_ods if x[1]==SHOT_DEST)}")

    # Matrix inventory: which matrices are 15-min demand for cars etc.
    # Sum values for ramp zone ODs per matrix
    print("\nPer-matrix sums for ramp zone ODs (dest=10 only):")
    dest10_ods = {od for od in ramp_zone_ods if od[1] == SHOT_DEST} or shot_ods
    # Prefer actual ramp paths to dest 10; if empty use shot
    if not {od for od in ramp_zone_ods if od[1] == SHOT_DEST}:
        dest10_ods = shot_ods
        print("No ramp paths to zone 10 in weg — falling back to screenshot ODs in trax")
    else:
        # Also include screenshot ODs that appear in trax even if path list incomplete?
        dest10_ods = {od for od in ramp_zone_ods if od[1] == SHOT_DEST}
        # User said origins from flow bundle screenshot — intersect
        if dest10_ods & shot_ods:
            dest10_ods = dest10_ods & shot_ods
        print("Using dest10_ods", sorted(dest10_ods))

    # Actually user attached flow bundle with those origins and dest 10.
    # Use screenshot OD list for trax scaling; verify they use the ramp via path file.
    # Check each screenshot origin whether any path o_lot->dest10 uses 10108
    print("\nScreenshot origin path check via 10108 to zone 10:")
    for z in sorted(SHOT_ORIGINS):
        olots = zone_to_lots[z]
        dlots = zone_to_lots[SHOT_DEST]
        hits = [p for p in ramp_paths if p[0] in olots and p[1] in dlots]
        print(f"  zone {z}: {len(hits)} paths", hits[:2])

    # Broader: any path from screenshot origin lots via 10108 (any dest)
    print("\nScreenshot origins via 10108 any dest:")
    for z in sorted(SHOT_ORIGINS):
        olots = zone_to_lots[z]
        hits = [p for p in ramp_paths if p[0] in olots]
        dests = Counter(p[3] for p in hits)
        print(f"  zone {z}: {len(hits)} paths dests={dests}")


if __name__ == "__main__":
    main()
