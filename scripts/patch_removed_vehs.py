"""
Add vehicles removed in a Vissim .err file back into Node movement VEHS(ALL).

Subsequent-link removals are mapped through EDGE LINKSEQ in the AM .weg file
to the evaluated node movement they would have completed.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

SUB_RE = re.compile(
    r'Simulation second ([0-9.]+): Vehicle (\d+).*?'
    r'end of link "(\d+)" without finding the subsequent link \("(\d+)"\)'
)
LANE_RE = re.compile(
    r'Simulation second ([0-9.]+):.*?[Vv]ehicle (\d+).*?'
    r'was removed from link "(\d+)'
)

# err (fromLink, subsequentLink) -> node movement (fromLink, toLink)
# Derived from WFBC_AM_2036_Option4a_094.weg EDGE LINKSEQ + Node_AM_Opt4a movements.
PAIR_TO_MOVEMENT = {
    ("175", "10207"): ("2380", "90"),  # node 85
    ("2043", "11243"): ("2380", "90"),  # same path, earlier break
    ("274071", "285123"): ("2044", "271781"),  # node 78
    ("274071", "285124"): ("2044", "271781"),
    ("2044", "285127"): ("2044", "271781"),
    ("287125", "12434"): ("287126", "287127"),  # node 92
    ("2482", "13574"): ("2485", "2483"),  # node 324
}

# Lane-change removals with a clear fromLink in node results.
# Link -> list of (from, to) movements to split across (proportional).
LANE_FROM_MOVEMENTS = {
    "908": None,  # filled at runtime: all movements with fromLink==908
}


def parse_tint(t: str):
    a, b = t.split("-")
    return int(a), int(b)


def load_edges(weg_path: Path):
    text = weg_path.read_text(encoding="utf-8", errors="replace")
    edges = []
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
        links = [x.strip() for x in parts[3].split(",") if x.strip()]
        edges.append({"fromNode": parts[1], "toNode": parts[2], "links": links})
    return edges


def main():
    err_path = Path(sys.argv[1])
    node_path = Path(sys.argv[2])
    apply = "--apply" in sys.argv

    # Parse removals
    pair_events = defaultdict(list)  # (frm,conn) -> [sec,...]
    lane_events = defaultdict(list)  # link -> [sec,...]
    for line in err_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = SUB_RE.search(line)
        if m:
            sec, _v, frm, to = m.groups()
            pair_events[(frm, to)].append(float(sec))
            continue
        m = LANE_RE.search(line)
        if m:
            sec, _v, link = m.groups()
            lane_events[link].append(float(sec))

    print(f"subsequent-link removals: {sum(len(v) for v in pair_events.values())}")
    print(f"lane-change removals: {sum(len(v) for v in lane_events.values())}")

    lines = node_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    header_i = next(i for i, L in enumerate(lines) if L.startswith("$MOVEMENTEVALUATION"))
    header = lines[header_i].rstrip("\n").split("\t")
    cols = [c.split(":")[-1] if i == 0 else c for i, c in enumerate(header)]
    i_from = cols.index("MOVEMENT\\FROMLINK")
    i_to = cols.index("MOVEMENT\\TOLINK")
    i_vehs = cols.index("VEHS(ALL)")
    i_vehs10 = cols.index("VEHS(10)") if "VEHS(10)" in cols else None
    i_time = cols.index("TIMEINT")
    i_move = cols.index("MOVEMENT")

    # Index: (from,to,timeint) -> line index ; also node totals
    move_idx = {}
    node_total_idx = {}  # (nodeId, timeint) -> line
    timeints = set()
    from_movements = defaultdict(list)  # fromLink -> list of (to, moveName) unique

    for i in range(header_i + 1, len(lines)):
        parts = lines[i].rstrip("\n").split("\t")
        if len(parts) <= i_vehs:
            continue
        tint = parts[i_time]
        timeints.add(tint)
        frm, to = parts[i_from], parts[i_to]
        move = parts[i_move]
        if not frm and not to:
            node_total_idx[(move, tint)] = i
            continue
        if frm and to:
            move_idx[(frm, to, tint)] = i
            if all(to != existing_to for existing_to, _name in from_movements[frm]):
                from_movements[frm].append((to, move))

    sorted_tints = sorted(timeints, key=lambda t: parse_tint(t)[0])
    print(f"timeints: {sorted_tints}")

    def tint_for(sec: float):
        for t in sorted_tints:
            a, b = parse_tint(t)
            if a <= sec < b:
                return t
        return None  # warm-up or after

    # Build additions: (from,to,tint) -> count
    additions = Counter()
    skipped_warmup = 0
    unmapped = 0

    print("\n=== subsequent-link mapping ===")
    for (frm, conn), secs in sorted(pair_events.items(), key=lambda x: -len(x[1])):
        dest = PAIR_TO_MOVEMENT.get((frm, conn))
        if not dest:
            print(f"  UNMAPPED {len(secs)}  {frm}->{conn}")
            unmapped += len(secs)
            continue
        df, dt = dest
        by_t = Counter()
        for sec in secs:
            t = tint_for(sec)
            if t is None:
                skipped_warmup += 1
                continue
            by_t[t] += 1
            additions[(df, dt, t)] += 1
        print(f"  {len(secs):3d}  {frm}->{conn}  =>  {df}->{dt}  {dict(by_t)}")

    # Lane-change: proportional on known fromLinks
    print("\n=== lane-change mapping ===")
    for link, secs in sorted(lane_events.items(), key=lambda x: -len(x[1])):
        moves = from_movements.get(link, [])
        if not moves:
            print(f"  SKIP {len(secs)} on link {link} (no fromLink movements)")
            continue
        # Use first timeint volumes as weights
        weights = {}
        for to, _name in moves:
            # sum VEHS across intervals as weight
            total = 0.0
            for t in sorted_tints:
                li = move_idx.get((link, to, t))
                if li is None:
                    continue
                p = lines[li].rstrip("\n").split("\t")
                try:
                    total += float(p[i_vehs] or 0)
                except ValueError:
                    pass
            weights[to] = max(total, 0.0)
        wsum = sum(weights.values()) or len(weights)
        # Allocate each vehicle to a movement by largest remainder / proportional floor
        alloc_by_to = Counter()
        # simpler: for each event, pick movement with highest remaining share
        targets = list(weights.keys())
        # cumulative proportional assignment
        raw = {to: len(secs) * (weights[to] / wsum) for to in targets}
        floors = {to: int(raw[to]) for to in targets}
        remainders = sorted(targets, key=lambda to: raw[to] - floors[to], reverse=True)
        leftover = len(secs) - sum(floors.values())
        for to in targets:
            alloc_by_to[to] = floors[to]
        for k in range(leftover):
            alloc_by_to[remainders[k % len(remainders)]] += 1

        # Distribute each to's count across timeints by event times (re-bucket secs)
        # Assign secs in order to movements then bucket — approximate: bucket secs first, then split
        by_t = Counter(tint_for(s) for s in secs)
        by_t.pop(None, None)
        print(f"  {len(secs)} on {link} => split {dict(alloc_by_to)} across {moves}")

        # Place vehicles: for each tint, split tint's count proportionally
        for t, tcount in by_t.items():
            if t is None:
                skipped_warmup += tcount
                continue
            raw_t = {to: tcount * (weights[to] / wsum) for to in targets}
            floors_t = {to: int(raw_t[to]) for to in targets}
            rem_t = sorted(targets, key=lambda to: raw_t[to] - floors_t[to], reverse=True)
            left_t = tcount - sum(floors_t.values())
            for to in targets:
                add = floors_t[to]
                additions[(link, to, t)] += add
            for k in range(left_t):
                additions[(link, rem_t[k % len(rem_t)], t)] += 1

        skipped_warmup += sum(1 for s in secs if tint_for(s) is None)

    print(f"\nskipped outside eval intervals: {skipped_warmup}")
    print(f"unmapped subsequent: {unmapped}")
    print(f"total VEHS to add: {sum(additions.values())}")
    print("additions by movement/interval:")
    for (frm, to, t), c in sorted(additions.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])):
        print(f"  +{c:3d}  {frm}->{to}  {t}")

    if not apply:
        print("\nDry run. Re-run with --apply to write the file.")
        return

    # Apply additions
    applied = 0
    missing = []
    for (frm, to, t), add in additions.items():
        li = move_idx.get((frm, to, t))
        if li is None:
            missing.append((frm, to, t, add))
            continue
        parts = lines[li].rstrip("\n").split("\t")
        while len(parts) <= i_vehs:
            parts.append("")
        try:
            old = float(parts[i_vehs] or 0)
        except ValueError:
            old = 0.0
        new = old + add
        parts[i_vehs] = str(int(round(new)))
        # Prefer attributing to VEHS(10) (cars) when that column exists
        if i_vehs10 is not None and i_vehs10 < len(parts):
            try:
                old10 = float(parts[i_vehs10] or 0)
            except ValueError:
                old10 = 0.0
            parts[i_vehs10] = str(int(round(old10 + add)))
        lines[li] = "\t".join(parts) + ("\n" if lines[li].endswith("\n") else "")

        # bump node total
        move = parts[i_move]
        node_id = move.split("-", 1)[0]
        ti = node_total_idx.get((node_id, t))
        if ti is not None:
            p2 = lines[ti].rstrip("\n").split("\t")
            try:
                ot = float(p2[i_vehs] or 0)
            except ValueError:
                ot = 0.0
            p2[i_vehs] = str(int(round(ot + add)))
            if i_vehs10 is not None and i_vehs10 < len(p2):
                try:
                    o10 = float(p2[i_vehs10] or 0)
                except ValueError:
                    o10 = 0.0
                p2[i_vehs10] = str(int(round(o10 + add)))
            lines[ti] = "\t".join(p2) + ("\n" if lines[ti].endswith("\n") else "")
        applied += add

    backup = node_path.with_suffix(node_path.suffix + ".bak")
    if not backup.exists():
        backup.write_bytes(node_path.read_bytes())
        print(f"backup written: {backup}")

    node_path.write_text("".join(lines), encoding="utf-8")
    print(f"applied +{applied} to {node_path}")
    if missing:
        print("MISSING rows:")
        for m in missing:
            print(" ", m)


if __name__ == "__main__":
    main()
