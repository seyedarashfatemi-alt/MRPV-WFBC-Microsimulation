"""
Build two Christies IB (link 10108) demand versions from M000245.trax.bak:
  1) Opt3c ratios for 2-6pm + 1pm using mean of those ratios
  2) Flat 10% reduction for 1-6pm

Writes:
  M000245.trax              (Opt3c version)
  M000245_10pct.trax        (10% version)
  Christies_hourly_reduction_table.csv
"""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

DIR = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)")
TRAX = DIR / "M000245.trax"
BAK = DIR / "M000245.trax.bak"
TRAX_10 = DIR / "M000245_10pct.trax"
WEG = DIR / "WFBC_PM_2036_Option4a_081.weg"
ZONES = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\Zones_Lots_PM_opt4a.txt")
OUT_CSV = DIR / "Christies_hourly_reduction_table.csv"

RAMP = 10108
OPT4A = {14: 1072, 15: 1004, 16: 922, 17: 846, 18: 754}
OPT3C = {14: 970, 15: 924, 16: 844, 17: 800, 18: 686}
SCALE_3C = {h: OPT3C[h] / OPT4A[h] for h in OPT4A}
# 1pm (13): no chart — use mean of 2-6pm Opt3c/4a ratios
SCALE_3C[13] = sum(SCALE_3C[h] for h in OPT4A) / len(OPT4A)
SCALE_10 = {h: 0.90 for h in range(13, 19)}  # 1pm-6pm

CLASS_STARTS = [101, 123, 145, 167]
CLASS_LEN = 22
HOUR_LABEL = {13: "1pm", 14: "2pm", 15: "3pm", 16: "4pm", 17: "5pm", 18: "6pm"}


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


def ramp_zone_ods(weg: Path, lot_to_zone: dict) -> set[tuple[int, int]]:
    text = weg.read_text(encoding="utf-8", errors="replace")
    edges, paths = {}, []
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
            if sum(vols) <= 0:
                continue
            links = []
            for e in seq:
                links.extend(edges.get(e, []))
            if RAMP not in links:
                continue
            oz, dz = lot_to_zone.get(o), lot_to_zone.get(d)
            if oz is not None and dz is not None:
                paths.append((oz, dz))
    return set(paths)


def clock_for_matrix(mno: int):
    for start in CLASS_STARTS:
        if start <= mno < start + CLASS_LEN:
            return 13 + (mno - start) // 4
    return None


def fmt_val(v: float, original: str) -> str:
    if "." in original:
        decimals = min(max(len(original.split(".", 1)[1]), 2), 8)
        return f"{v:.{decimals}f}"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.5f}"


def apply_scales(text: str, ods: set, scales: dict[int, float]):
    cell_re = re.compile(
        r'(<matrixZoneElement fromZone="(\d+)" toZone="(\d+)" value=")([^"]*)("\s*/>)'
    )
    matrix_re = re.compile(r'<matrix no="(\d+)">(.*?)</matrix>', re.S)
    before_h = defaultdict(float)
    after_h = defaultdict(float)
    out = []
    last = 0
    ncells = 0
    for m in matrix_re.finditer(text):
        out.append(text[last : m.start()])
        mno = int(m.group(1))
        body = m.group(2)
        clock = clock_for_matrix(mno)
        scale = scales.get(clock) if clock is not None else None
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
            nb.append(f"{el.group(1)}{fmt_val(new, val_s)}{el.group(5)}")
            b_last = el.end()
            ncells += 1
            before_h[clock] += old
            after_h[clock] += new
        nb.append(body[b_last:])
        out.append(f'<matrix no="{mno}">{"".join(nb)}</matrix>')
        last = m.end()
    out.append(text[last:])
    return "".join(out), ncells, before_h, after_h


def write_trax(path: Path, raw: bytes, new_text: str):
    bom = raw.startswith(b"\xef\xbb\xbf")
    out = new_text.encode("utf-8")
    if bom:
        out = b"\xef\xbb\xbf" + out
    path.write_bytes(out)


def main():
    if not BAK.exists():
        raise SystemExit(f"Missing {BAK}")
    lot_to_zone = load_zone_lots(ZONES)
    ods = ramp_zone_ods(WEG, lot_to_zone)
    print(f"Target ODs using link {RAMP}: {len(ods)}")
    print(f"Opt3c scales: " + ", ".join(f"{HOUR_LABEL[h]} x{SCALE_3C[h]:.4f}" for h in sorted(SCALE_3C)))
    print(f"10% scales:   " + ", ".join(f"{HOUR_LABEL[h]} x{SCALE_10[h]:.2f}" for h in sorted(SCALE_10)))

    raw = BAK.read_bytes()
    text = raw.decode("utf-8-sig")

    text_3c, n1, b1, a1 = apply_scales(text, ods, SCALE_3C)
    text_10, n2, b2, a2 = apply_scales(text, ods, SCALE_10)

    write_trax(TRAX, raw, text_3c)
    write_trax(TRAX_10, raw, text_10)
    # keep bak as original
    print(f"wrote Opt3c (+1pm): {TRAX}  cells={n1}")
    print(f"wrote 10% (1-6pm):  {TRAX_10}  cells={n2}")

    rows = []
    print("\nHourly reduction table")
    print(f"{'Hour':>6} {'Initial':>10} {'Opt3c':>10} {'Δ Opt3c':>10} {'10%':>10} {'Δ 10%':>10}")
    for h in range(13, 19):
        label = HOUR_LABEL[h]
        init = b1[h]  # same initial for both
        opt = a1[h]
        ten = a2[h]
        rows.append(
            {
                "hour": label,
                "initial": round(init, 1),
                "opt3c_final": round(opt, 1),
                "opt3c_reduction": round(opt - init, 1),
                "opt3c_scale": round(SCALE_3C[h], 5),
                "pct10_final": round(ten, 1),
                "pct10_reduction": round(ten - init, 1),
                "pct10_scale": 0.9,
            }
        )
        print(
            f"{label:>6} {init:10.1f} {opt:10.1f} {opt-init:10.1f} {ten:10.1f} {ten-init:10.1f}"
        )

    tot_i = sum(b1[h] for h in range(13, 19))
    tot_3 = sum(a1[h] for h in range(13, 19))
    tot_10 = sum(a2[h] for h in range(13, 19))
    rows.append(
        {
            "hour": "TOTAL 1-6pm",
            "initial": round(tot_i, 1),
            "opt3c_final": round(tot_3, 1),
            "opt3c_reduction": round(tot_3 - tot_i, 1),
            "opt3c_scale": "",
            "pct10_final": round(tot_10, 1),
            "pct10_reduction": round(tot_10 - tot_i, 1),
            "pct10_scale": 0.9,
        }
    )
    print(
        f"{'TOTAL':>6} {tot_i:10.1f} {tot_3:10.1f} {tot_3-tot_i:10.1f} {tot_10:10.1f} {tot_10-tot_i:10.1f}"
    )

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"\nCSV: {OUT_CSV}")
    print(f"Note: 1pm Opt3c scale = mean of 2-6pm chart ratios ({SCALE_3C[13]:.4f})")


if __name__ == "__main__":
    main()
