"""Map Christies inbound ODs via path file, then plan/scale trax demand to Opt3c."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
import xml.etree.ElementTree as ET

TRAX = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
BEW = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.bew")
ZONES = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\Zones_Lots_PM_opt4a.txt")

# Screenshot zone labels
SHOT_ORIGINS = {8, 9, 81, 82, 83, 85, 86, 91, 92, 93, 94, 100045}
SHOT_DEST = 10

OPT4A = [1072, 1004, 922, 846, 754]  # 2..6pm
OPT3C = [970, 924, 844, 800, 686]

RAMP_LINK = 2482  # best match to chart; Christies inbound corridor


def load_zone_lots(path: Path):
    lot_to_zone = {}
    zone_to_lots = defaultdict(set)
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("$"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        try:
            lot = int(parts[0])
            zone = int(parts[6])
        except ValueError:
            continue
        lot_to_zone[lot] = zone
        zone_to_lots[zone].add(lot)
    return lot_to_zone, zone_to_lots


def parse_weg(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    edges = {}
    paths = []  # (fromLot, toLot, edgeList)
    mode = None
    for line in text.splitlines():
        if line.startswith("$EDGE:"):
            mode = "edge"
            continue
        if line.startswith("$PATH:"):
            mode = "path"
            continue
        if line.startswith("$"):
            mode = None
            continue
        if not line.strip() or line.startswith("*"):
            continue
        if mode == "edge":
            parts = line.split(";")
            if len(parts) < 4:
                continue
            edges[int(parts[0])] = [int(x) for x in parts[3].split(",") if x.strip()]
        elif mode == "path":
            # typical: NO;ORIGINPARKINGLOT;DESTPARKINGLOT;EDGESEQ;...
            parts = line.split(";")
            if len(parts) < 4:
                continue
            try:
                o = int(parts[1])
                d = int(parts[2])
                seq = [int(x) for x in parts[3].split(",") if x.strip()]
            except ValueError:
                continue
            paths.append((o, d, seq))
    return edges, paths


def parse_bew(path: Path):
    """Return list of volume vectors aligned with PATH table order if possible."""
    text = path.read_text(encoding="utf-8", errors="replace")
    # Find volume tables - common: $PATHVOL or similar
    headers = [ln for ln in text.splitlines() if ln.startswith("$")]
    print("BEW tables:", headers[:40])
    print("BEW size lines", text.count("\n"))
    # dump first 80 non-empty lines
    n = 0
    for ln in text.splitlines():
        if not ln.strip():
            continue
        print(ln[:200])
        n += 1
        if n >= 60:
            break
    return text


def main():
    lot_to_zone, zone_to_lots = load_zone_lots(ZONES)
    print("shot origin zones -> lots:")
    origin_lots = set()
    for z in sorted(SHOT_ORIGINS):
        lots = zone_to_lots.get(z, set())
        print(f"  zone {z}: lots {sorted(lots)}")
        origin_lots |= lots
    dest_lots = zone_to_lots.get(SHOT_DEST, set())
    print(f"dest zone {SHOT_DEST}: lots {sorted(dest_lots)}")

    edges, paths = parse_weg(WEG)
    print(f"weg edges={len(edges)} paths={len(paths)}")

    # Which paths use ramp link and match screenshot OD zones
    ramp_paths = []
    for o, d, seq in paths:
        links = []
        for e in seq:
            links.extend(edges.get(e, []))
        if RAMP_LINK not in links:
            continue
        oz = lot_to_zone.get(o)
        dz = lot_to_zone.get(d)
        ramp_paths.append((o, d, oz, dz, seq))

    print(f"paths via link {RAMP_LINK}: {len(ramp_paths)}")
    od_zone = Counter()
    od_lot = Counter()
    for o, d, oz, dz, seq in ramp_paths:
        od_lot[(o, d)] += 1
        od_zone[(oz, dz)] += 1
    print("zone OD counts (path count):", od_zone.most_common(30))
    print("lot OD counts:", od_lot.most_common(30))

    # Filter to screenshot origins + dest 10
    shot_paths = [
        p for p in ramp_paths if p[2] in SHOT_ORIGINS and p[3] == SHOT_DEST
    ]
    print(f"screenshot OD paths via ramp: {len(shot_paths)}")
    print("lot pairs:", Counter((o, d) for o, d, *_ in shot_paths))

    # All ramp paths ending at zone 10
    to10 = [p for p in ramp_paths if p[3] == SHOT_DEST]
    print(f"all ramp paths to zone 10: {len(to10)}")
    print("origins zones to 10:", Counter(p[2] for p in to10).most_common(20))
    print("origin lots to 10:", Counter(p[0] for p in to10).most_common(20))

    # BEW peek
    print("\n=== BEW peek ===")
    parse_bew(BEW)

    # TRAX matrices overview + values for relevant OD
    print("\n=== TRAX ===")
    text = TRAX.read_text(encoding="utf-8", errors="replace")
    # Collect all lot ODs that use ramp (any dest) - for demand scaling we need
    # the OD pairs whose paths use the ramp. Prefer zone-level screenshot filter
    # if non-empty; else all ramp ODs.
    target_lot_ods = {(o, d) for o, d, oz, dz, _ in ramp_paths}
    if shot_paths:
        target_lot_ods = {(o, d) for o, d, *_ in shot_paths}
        print("Using screenshot-filtered lot ODs")
    else:
        # fallback: all paths via ramp (lot level)
        print("Screenshot filter empty/weak — using ALL ramp lot ODs")
        # Actually user said use origins and destinations from flow bundle.
        # Dest 10 is clear. Origins from screenshot. If zone mapping misses
        # 100045 etc, include all origins that appear on ramp going to dest 10.
        if to10:
            target_lot_ods = {(o, d) for o, d, *_ in to10}
            print("Using all ramp->zone10 lot ODs:", target_lot_ods)

    # Parse matrix values for those ODs
    # Matrix numbers often encode time period / vehicle class
    mat_vals = defaultdict(list)  # matrix -> list of (from,to,value, tag_type)
    for m in re.finditer(r'<matrix no="(\d+)">(.*?)</matrix>', text, re.S):
        mno = int(m.group(1))
        body = m.group(2)
        for el in re.finditer(
            r'<matrixZoneElement fromZone="(\d+)" toZone="(\d+)"(?: value="([^"]*)")?\s*/>',
            body,
        ):
            fz, tz, val = el.group(1), el.group(2), el.group(3)
            fz_i, tz_i = int(fz), int(tz)
            if (fz_i, tz_i) in target_lot_ods or (
                lot_to_zone.get(fz_i) in SHOT_ORIGINS and lot_to_zone.get(tz_i) == SHOT_DEST
            ):
                mat_vals[mno].append((fz_i, tz_i, val))

    print("matrices with matching OD elements:")
    for mno in sorted(mat_vals):
        items = mat_vals[mno]
        # sum numeric values
        s = 0.0
        nnum = 0
        for fz, tz, val in items:
            if val is not None and val != "":
                try:
                    s += float(val)
                    nnum += 1
                except ValueError:
                    pass
        print(f"  matrix {mno}: {len(items)} elems, {nnum} with values, sum={s:.4f}")
        if len(items) <= 20:
            print("   ", items[:20])
        else:
            print("   sample", items[:8])

    # Also check if trax uses ZONE numbers not lot numbers
    print("\nTrying zone-number ODs in trax (screenshot zones -> 10):")
    zone_ods = {(z, SHOT_DEST) for z in SHOT_ORIGINS}
    mat_zone = defaultdict(list)
    for m in re.finditer(r'<matrix no="(\d+)">(.*?)</matrix>', text, re.S):
        mno = int(m.group(1))
        body = m.group(2)
        for el in re.finditer(
            r'<matrixZoneElement fromZone="(\d+)" toZone="(\d+)"(?: value="([^"]*)")?\s*/>',
            body,
        ):
            fz, tz, val = int(el.group(1)), int(el.group(2)), el.group(3)
            if (fz, tz) in zone_ods:
                mat_zone[mno].append((fz, tz, val))
    for mno in sorted(mat_zone):
        items = mat_zone[mno]
        s = sum(float(v) for *_, v in items if v not in (None, ""))
        print(f"  matrix {mno}: {len(items)} elems sum={s:.4f} sample={items[:10]}")


if __name__ == "__main__":
    main()
