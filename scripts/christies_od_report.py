"""Report OD demand changes: M000245.trax.bak vs M000245.trax for link 10108 ODs."""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

TRAX = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax")
BAK = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax.bak")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
ZONES = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\Zones_Lots_PM_opt4a.txt")
OUT = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\Christies_10108_OD_changes.csv")

RAMP = 10108
CLASS_STARTS = [101, 123, 145, 167]
CLASS_LEN = 22
HOUR_LABEL = {14: "2pm", 15: "3pm", 16: "4pm", 17: "5pm", 18: "6pm"}


def load_zone_lots(path: Path) -> dict[int, int]:
    lot_to_zone = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("$"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        try:
            lot_to_zone[int(parts[0])] = int(parts[6])
        except ValueError:
            continue
    return lot_to_zone


def ramp_zone_ods(weg: Path, lot_to_zone: dict) -> set[tuple[int, int]]:
    text = weg.read_text(encoding="utf-8", errors="replace")
    edges, paths = {}, []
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
        parts = line.split(";")
        if mode == "edge" and len(parts) >= 4:
            edges[int(parts[0])] = [int(x) for x in parts[3].split(",") if x.strip()]
        elif mode == "path" and len(parts) >= 4:
            try:
                o, d = int(parts[1]), int(parts[2])
                seq = [int(x) for x in parts[3].split(",") if x.strip()]
            except ValueError:
                continue
            paths.append((o, d, seq))
    ods = set()
    for o, d, seq in paths:
        links = []
        for e in seq:
            links.extend(edges.get(e, []))
        if RAMP not in links:
            continue
        oz, dz = lot_to_zone.get(o), lot_to_zone.get(d)
        if oz is not None and dz is not None:
            ods.add((oz, dz))
    return ods


def parse_matrix_od_sums(text: str, ods: set[tuple[int, int]]):
    """Sum OD values across all matrices, and also by clock hour for 2-6pm."""
    total = defaultdict(float)  # (o,d) -> sum all matrices
    by_hour = defaultdict(lambda: defaultdict(float))  # hour -> (o,d) -> sum
    cell_re = re.compile(
        r'<matrixZoneElement fromZone="(\d+)" toZone="(\d+)" value="([^"]*)"\s*/>'
    )
    for m in re.finditer(r'<matrix no="(\d+)">(.*?)</matrix>', text, re.S):
        mno = int(m.group(1))
        clock = None
        for start in CLASS_STARTS:
            if start <= mno < start + CLASS_LEN:
                clock = 13 + (mno - start) // 4
                break
        for el in cell_re.finditer(m.group(2)):
            o, d = int(el.group(1)), int(el.group(2))
            if (o, d) not in ods:
                continue
            try:
                v = float(el.group(3))
            except ValueError:
                continue
            total[(o, d)] += v
            if clock in HOUR_LABEL:
                by_hour[clock][(o, d)] += v
    return total, by_hour


def main():
    lot_to_zone = load_zone_lots(ZONES)
    ods = ramp_zone_ods(WEG, lot_to_zone)
    bak = BAK.read_text(encoding="utf-8-sig")
    cur = TRAX.read_text(encoding="utf-8-sig")

    before_tot, before_h = parse_matrix_od_sums(bak, ods)
    after_tot, after_h = parse_matrix_od_sums(cur, ods)

    rows = []
    for od in sorted(ods):
        b = before_tot.get(od, 0.0)
        a = after_tot.get(od, 0.0)
        if abs(b - a) < 1e-9 and b == 0 and a == 0:
            # still list if present in scaled window
            bh = sum(before_h[h].get(od, 0.0) for h in HOUR_LABEL)
            ah = sum(after_h[h].get(od, 0.0) for h in HOUR_LABEL)
            if abs(bh - ah) < 1e-9:
                continue
        row = {
            "fromZone": od[0],
            "toZone": od[1],
            "initial_total_all_matrices": round(b, 5),
            "final_total_all_matrices": round(a, 5),
            "delta_total": round(a - b, 5),
        }
        for h, label in HOUR_LABEL.items():
            bi = before_h[h].get(od, 0.0)
            ai = after_h[h].get(od, 0.0)
            row[f"initial_{label}"] = round(bi, 5)
            row[f"final_{label}"] = round(ai, 5)
            row[f"delta_{label}"] = round(ai - bi, 5)
        rows.append(row)

    rows.sort(key=lambda r: abs(r["delta_total"]), reverse=True)

    fieldnames = [
        "fromZone",
        "toZone",
        "initial_total_all_matrices",
        "final_total_all_matrices",
        "delta_total",
    ]
    for label in HOUR_LABEL.values():
        fieldnames += [f"initial_{label}", f"final_{label}", f"delta_{label}"]

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    print(f"Changed ODs (non-zero delta in file): {len(rows)}")
    print(f"CSV written: {OUT}")
    print("\nTop 40 by |delta| (all-matrix totals over full file):")
    print(f"{'From':>6} {'To':>6} {'Initial':>12} {'Final':>12} {'Delta':>12}")
    for r in rows[:40]:
        print(
            f"{r['fromZone']:6d} {r['toZone']:6d} "
            f"{r['initial_total_all_matrices']:12.3f} "
            f"{r['final_total_all_matrices']:12.3f} "
            f"{r['delta_total']:12.3f}"
        )

    print("\n--- Hourly totals across all changed ODs (2-6pm scaled windows) ---")
    print(f"{'Hour':>6} {'Initial':>12} {'Final':>12} {'Delta':>12}")
    for h, label in HOUR_LABEL.items():
        bi = sum(before_h[h].values())
        ai = sum(after_h[h].values())
        print(f"{label:>6} {bi:12.3f} {ai:12.3f} {ai-bi:12.3f}")

    print("\n--- Full OD list (compact: from-to initial->final) ---")
    for r in sorted(rows, key=lambda x: (x["fromZone"], x["toZone"])):
        print(
            f"{r['fromZone']}->{r['toZone']}: "
            f"{r['initial_total_all_matrices']:.3f} -> {r['final_total_all_matrices']:.3f} "
            f"(2pm {r['initial_2pm']:.2f}->{r['final_2pm']:.2f}, "
            f"3pm {r['initial_3pm']:.2f}->{r['final_3pm']:.2f}, "
            f"4pm {r['initial_4pm']:.2f}->{r['final_4pm']:.2f}, "
            f"5pm {r['initial_5pm']:.2f}->{r['final_5pm']:.2f}, "
            f"6pm {r['initial_6pm']:.2f}->{r['final_6pm']:.2f})"
        )


if __name__ == "__main__":
    main()
