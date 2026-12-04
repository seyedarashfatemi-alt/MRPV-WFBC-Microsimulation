"""
Restore M000245.trax from backup, then scale ONLY zone ODs whose
FROMPARKLOT->TOPARKLOT paths include link 10108 (ignore DynVehRoutDec paths).
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

TRAX = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax")
BAK = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax.bak")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
ZONES = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\Zones_Lots_PM_opt4a.txt")
FB = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\flowbundle_PM_opt4a.json")
OUT_CSV = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\Christies_10108_OD_changes.csv")

RAMP = 10108
OPT4A = {14: 1072, 15: 1004, 16: 922, 17: 846, 18: 754}
OPT3C = {14: 970, 15: 924, 16: 844, 17: 800, 18: 686}
SCALE = {h: OPT3C[h] / OPT4A[h] for h in OPT4A}
CLASS_STARTS = [101, 123, 145, 167]
CLASS_LEN = 22
HOUR_LABEL = {14: "2pm", 15: "3pm", 16: "4pm", 17: "5pm", 18: "6pm"}


def load_zone_lots(path: Path):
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


def parse_park_lot_paths(weg: Path):
    """Only $PATH tables with FROMPARKLOT;TOPARKLOT."""
    text = weg.read_text(encoding="utf-8", errors="replace")
    edges = {}
    paths = []  # (fromLot, toLot, edgeSeq, vols[24] or None)
    mode = None
    path_is_park = False
    for line in text.splitlines():
        if line.startswith("$EDGE:"):
            mode = "edge"
            path_is_park = False
            continue
        if line.startswith("$PATH:"):
            mode = "path"
            path_is_park = "FROMPARKLOT" in line and "TOPARKLOT" in line
            print("PATH table:", "PARKLOT" if path_is_park else "SKIP", line[:120])
            continue
        if line.startswith("$"):
            mode = None
            path_is_park = False
            continue
        if not line.strip() or line.startswith("*"):
            continue
        parts = line.split(";")
        if mode == "edge" and len(parts) >= 4:
            edges[int(parts[0])] = [int(x) for x in parts[3].split(",") if x.strip()]
        elif mode == "path" and path_is_park and len(parts) >= 4:
            try:
                o, d = int(parts[1]), int(parts[2])
                seq = [int(x) for x in parts[3].split(",") if x.strip()]
            except ValueError:
                continue
            vols = []
            for p in parts[4:]:
                p = p.strip()
                if not p:
                    continue
                try:
                    vols.append(float(p))
                except ValueError:
                    break
            paths.append((o, d, seq, vols))
    return edges, paths


def ods_via_ramp(edges, paths, lot_to_zone, require_vol: bool = True):
    """Zone ODs with a park-lot path that contains RAMP (optionally vol>0)."""
    ods = set()
    lot_ods = set()
    od_vol = Counter()
    n_paths = 0
    for o, d, seq, vols in paths:
        links = []
        for e in seq:
            links.extend(edges.get(e, []))
        if RAMP not in links:
            continue
        total_vol = sum(vols) if vols else 0.0
        if require_vol and total_vol <= 0:
            continue
        n_paths += 1
        lot_ods.add((o, d))
        oz, dz = lot_to_zone.get(o), lot_to_zone.get(d)
        if oz is not None and dz is not None:
            ods.add((oz, dz))
            od_vol[(oz, dz)] += total_vol
    return ods, lot_ods, od_vol, n_paths


def matrix_scale(mno: int):
    for start in CLASS_STARTS:
        if start <= mno < start + CLASS_LEN:
            clock_hour = 13 + (mno - start) // 4
            return SCALE.get(clock_hour), clock_hour
    return None, None


def fmt_val(v: float, original: str) -> str:
    if "." in original:
        decimals = len(original.split(".", 1)[1])
        decimals = min(max(decimals, 2), 8)
        s = f"{v:.{decimals}f}"
        return s
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.5f}"


def parse_sums(text: str, ods: set):
    total = defaultdict(float)
    by_hour = defaultdict(lambda: defaultdict(float))
    cell_re = re.compile(
        r'<matrixZoneElement fromZone="(\d+)" toZone="(\d+)" value="([^"]*)"\s*/>'
    )
    for m in re.finditer(r'<matrix no="(\d+)">(.*?)</matrix>', text, re.S):
        mno = int(m.group(1))
        _, clock = matrix_scale(mno)
        # matrix_scale returns scale for 2-6 only; compute clock for all class mats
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


def apply_scale(text: str, ods: set):
    cell_re = re.compile(
        r'(<matrixZoneElement fromZone="(\d+)" toZone="(\d+)" value=")([^"]*)("\s*/>)'
    )
    matrix_re = re.compile(r'<matrix no="(\d+)">(.*?)</matrix>', re.S)
    out = []
    last = 0
    changed_cells = 0
    for m in matrix_re.finditer(text):
        out.append(text[last : m.start()])
        mno = int(m.group(1))
        body = m.group(2)
        scale, clock = matrix_scale(mno)
        if scale is None:
            out.append(m.group(0))
            last = m.end()
            continue
        nb = []
        b_last = 0
        for el in cell_re.finditer(body):
            nb.append(body[b_last : el.start()])
            fz, tz = int(el.group(2)), int(el.group(3))
            val_s = el.group(4)
            if (fz, tz) not in ods:
                nb.append(el.group(0))
                b_last = el.end()
                continue
            try:
                old = float(val_s)
            except ValueError:
                nb.append(el.group(0))
                b_last = el.end()
                continue
            new = old * scale
            new_s = fmt_val(new, val_s)
            nb.append(f"{el.group(1)}{new_s}{el.group(5)}")
            b_last = el.end()
            changed_cells += 1
        nb.append(body[b_last:])
        out.append(f'<matrix no="{mno}">{"".join(nb)}</matrix>')
        last = m.end()
    out.append(text[last:])
    return "".join(out), changed_cells


def main():
    apply = "--apply" in sys.argv
    # Restore first if bak exists and current was previously modified
    if not BAK.exists():
        raise SystemExit(f"Missing backup {BAK}")

    lot_to_zone = load_zone_lots(ZONES)
    edges, paths = parse_park_lot_paths(WEG)
    print(f"park-lot paths: {len(paths)}")

    ods_vol, lot_ods_vol, od_vol, n_vol = ods_via_ramp(
        edges, paths, lot_to_zone, require_vol=True
    )
    ods_any, lot_ods_any, _, n_any = ods_via_ramp(
        edges, paths, lot_to_zone, require_vol=False
    )
    print(f"via {RAMP} with vol>0: {n_vol} paths, {len(lot_ods_vol)} lot-ODs, {len(ods_vol)} zone-ODs")
    print(f"via {RAMP} any path:   {n_any} paths, {len(lot_ods_any)} lot-ODs, {len(ods_any)} zone-ODs")
    print("zone ODs with volume (top 30 by path vol):")
    for (o, d), v in od_vol.most_common(30):
        print(f"  {o}->{d}: pathVol={v:.1f}")

    # Use volume>0 park-lot paths only
    ods = ods_vol
    print(f"\nTARGET zone ODs ({len(ods)}):")
    for o, d in sorted(ods):
        print(f"  {o}->{d}  pathVol={od_vol[(o,d)]:.1f}")

    # Work from backup (original)
    raw = BAK.read_bytes()
    text = raw.decode("utf-8-sig")

    before_tot, before_h = parse_sums(text, ods)
    new_text, ncells = apply_scale(text, ods)
    after_tot, after_h = parse_sums(new_text, ods)

    print(f"\nCells that would change: {ncells}")
    print("Hourly ramp-OD demand:")
    for h, label in HOUR_LABEL.items():
        b = sum(before_h[h].values())
        a = sum(after_h[h].values())
        print(f"  {label}: {b:.1f} -> {a:.1f}  (x{a/b if b else 0:.4f}, target x{SCALE[h]:.4f})")

    print("\nOD initial -> final (all-matrix totals), then 2-6pm:")
    rows = []
    for od in sorted(ods, key=lambda x: -abs(after_tot.get(x, 0) - before_tot.get(x, 0))):
        b, a = before_tot.get(od, 0.0), after_tot.get(od, 0.0)
        if abs(a - b) < 1e-9:
            continue
        print(
            f"  {od[0]}->{od[1]}: {b:.3f} -> {a:.3f}  "
            f"[2pm {before_h[14].get(od,0):.2f}->{after_h[14].get(od,0):.2f}; "
            f"3pm {before_h[15].get(od,0):.2f}->{after_h[15].get(od,0):.2f}; "
            f"4pm {before_h[16].get(od,0):.2f}->{after_h[16].get(od,0):.2f}; "
            f"5pm {before_h[17].get(od,0):.2f}->{after_h[17].get(od,0):.2f}; "
            f"6pm {before_h[18].get(od,0):.2f}->{after_h[18].get(od,0):.2f}]"
        )
        row = {
            "fromZone": od[0],
            "toZone": od[1],
            "pathVol": round(od_vol[od], 3),
            "initial_total": round(b, 5),
            "final_total": round(a, 5),
            "delta_total": round(a - b, 5),
        }
        for h, label in HOUR_LABEL.items():
            bi, ai = before_h[h].get(od, 0.0), after_h[h].get(od, 0.0)
            row[f"initial_{label}"] = round(bi, 5)
            row[f"final_{label}"] = round(ai, 5)
        rows.append(row)

    import csv

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(f"\nCSV: {OUT_CSV} ({len(rows)} ODs)")

    if not apply:
        print("\nDry run. Re-run with --apply to restore backup and write corrected trax.")
        return

    # Restore + write
    TRAX.write_bytes(raw)  # restore identical to bak first
    # then write scaled from bak content
    bom = raw.startswith(b"\xef\xbb\xbf")
    out_bytes = (("\ufeff" + new_text).encode("utf-8") if bom else new_text.encode("utf-8"))
    if bom and not out_bytes.startswith(b"\xef\xbb\xbf"):
        out_bytes = b"\xef\xbb\xbf" + new_text.encode("utf-8")
    TRAX.write_bytes(out_bytes)
    print(f"Restored from bak and wrote corrected {TRAX}")


if __name__ == "__main__":
    main()
