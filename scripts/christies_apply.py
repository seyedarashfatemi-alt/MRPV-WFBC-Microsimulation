"""
Scale Christies IB on-ramp (link 10108) OD demand in M000245.trax to Opt3c.

Finds all zone ODs whose PATH edge sequence includes link 10108, then scales
those matrix cells for 2pm-6pm by Opt3c/Opt4a hourly factors from the plot.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

TRAX = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
ZONES = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\Zones_Lots_PM_opt4a.txt")

RAMP = 10108
OPT4A = {14: 1072, 15: 1004, 16: 922, 17: 846, 18: 754}
OPT3C = {14: 970, 15: 924, 16: 844, 17: 800, 18: 686}
SCALE = {h: OPT3C[h] / OPT4A[h] for h in OPT4A}

# 4 vehicle-class blocks of 22 x 15-min matrices starting at 1:00pm
CLASS_STARTS = [101, 123, 145, 167]
CLASS_LEN = 22  # matrices 101-122, 123-144, 145-166, 167-188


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

    ods: set[tuple[int, int]] = set()
    for o, d, seq in paths:
        links: list[int] = []
        for e in seq:
            links.extend(edges.get(e, []))
        if RAMP not in links:
            continue
        oz, dz = lot_to_zone.get(o), lot_to_zone.get(d)
        if oz is not None and dz is not None:
            ods.add((oz, dz))
    return ods


def matrix_scale(mno: int) -> float | None:
    """Return scale factor for matrix, or None if not in 2-6pm window."""
    for start in CLASS_STARTS:
        if start <= mno < start + CLASS_LEN:
            t = mno - start  # 0..21 ; each step = 15 min from 13:00
            clock_hour = 13 + t // 4
            return SCALE.get(clock_hour)
    return None


def fmt_val(v: float, original: str) -> str:
    """Preserve similar precision to the original string."""
    if "." in original:
        decimals = len(original.split(".", 1)[1])
        decimals = min(max(decimals, 2), 8)
        return f"{v:.{decimals}f}".rstrip("0").rstrip(".") if decimals else str(int(round(v)))
    # fallback
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.5f}".rstrip("0").rstrip(".")


def main():
    apply = "--apply" in sys.argv
    lot_to_zone = load_zone_lots(ZONES)
    ods = ramp_zone_ods(WEG, lot_to_zone)
    print(f"Link {RAMP}: {len(ods)} zone ODs to scale")
    print("Hourly scales (3c/4a):", {h: round(SCALE[h], 5) for h in SCALE})

    raw = TRAX.read_bytes()
    # Keep UTF-8 text; Vissim files may have BOM
    text = raw.decode("utf-8-sig")
    bom = raw.startswith(b"\xef\xbb\xbf")

    cell_re = re.compile(
        r'(<matrixZoneElement fromZone="(\d+)" toZone="(\d+)" value=")([^"]*)("\s*/>)'
    )
    matrix_re = re.compile(r'<matrix no="(\d+)">(.*?)</matrix>', re.S)

    changed_cells = 0
    changed_matrices = 0
    sum_before = 0.0
    sum_after = 0.0
    per_hour_before = {h: 0.0 for h in SCALE}
    per_hour_after = {h: 0.0 for h in SCALE}

    out_parts: list[str] = []
    last = 0
    for m in matrix_re.finditer(text):
        out_parts.append(text[last : m.start()])
        mno = int(m.group(1))
        body = m.group(2)
        scale = matrix_scale(mno)
        if scale is None:
            out_parts.append(m.group(0))
            last = m.end()
            continue

        clock_hour = None
        for start in CLASS_STARTS:
            if start <= mno < start + CLASS_LEN:
                clock_hour = 13 + (mno - start) // 4
                break

        new_body_parts: list[str] = []
        b_last = 0
        mat_changed = False
        for el in cell_re.finditer(body):
            new_body_parts.append(body[b_last : el.start()])
            fz, tz = int(el.group(2)), int(el.group(3))
            val_s = el.group(4)
            if (fz, tz) not in ods:
                new_body_parts.append(el.group(0))
                b_last = el.end()
                continue
            try:
                old = float(val_s)
            except ValueError:
                new_body_parts.append(el.group(0))
                b_last = el.end()
                continue
            new = old * scale
            new_s = fmt_val(new, val_s)
            # Avoid scientific notation / ensure parseable
            try:
                if abs(float(new_s) - new) > 1e-6:
                    new_s = f"{new:.5f}"
            except ValueError:
                new_s = f"{new:.5f}"

            new_body_parts.append(f"{el.group(1)}{new_s}{el.group(5)}")
            b_last = el.end()
            changed_cells += 1
            mat_changed = True
            sum_before += old
            sum_after += new
            if clock_hour in per_hour_before:
                per_hour_before[clock_hour] += old
                per_hour_after[clock_hour] += new
        new_body_parts.append(body[b_last:])
        if mat_changed:
            changed_matrices += 1
        out_parts.append(f'<matrix no="{mno}">{"".join(new_body_parts)}</matrix>')
        last = m.end()
    out_parts.append(text[last:])
    new_text = "".join(out_parts)

    print(f"\nMatrices touched: {changed_matrices}")
    print(f"Cells scaled: {changed_cells}")
    print(f"Ramp-OD demand sum (scaled windows): {sum_before:.1f} -> {sum_after:.1f}")
    print("Per clock-hour demand (all classes, ramp ODs):")
    for h in SCALE:
        b, a = per_hour_before[h], per_hour_after[h]
        ratio = (a / b) if b else 0
        print(
            f"  {h}:00  {b:.1f} -> {a:.1f}  (x{ratio:.4f}, target x{SCALE[h]:.4f})"
            f"  chart {OPT4A[h]} -> {OPT3C[h]}"
        )

    if not apply:
        print("\nDry run. Re-run with --apply to write the file.")
        return

    bak = TRAX.with_suffix(TRAX.suffix + ".bak")
    if not bak.exists():
        bak.write_bytes(raw)
        print(f"backup: {bak}")
    out_bytes = ("\ufeff" + new_text).encode("utf-8") if bom else new_text.encode("utf-8")
    # If original had BOM via utf-8-sig decode, re-add it
    if raw.startswith(b"\xef\xbb\xbf") and not out_bytes.startswith(b"\xef\xbb\xbf"):
        out_bytes = b"\xef\xbb\xbf" + new_text.encode("utf-8")
    TRAX.write_bytes(out_bytes)
    print(f"wrote {TRAX}")


if __name__ == "__main__":
    main()
