"""Convert Vissim .weg + .bew into compact JSON for the map flow-bundle UI."""
from __future__ import annotations

import json
import re
from pathlib import Path

DATA = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data")

FILES = {
    ("base", "AM"): {
        "weg": DATA / "WFBC_AM_Base.weg",
        "bew": DATA / "WFBC_AM_Base.bew",
        "out": DATA / "flowbundle_AM_base.json",
        "hour_offset": 4,
    },
    ("base", "PM"): {
        "weg": DATA / "WFBC_PM_Base.weg",
        "bew": DATA / "WFBC_PM_Base.bew",
        "out": DATA / "flowbundle_PM_base.json",
        "hour_offset": 13,
    },
    ("opt3", "AM"): {
        "weg": DATA / "WFBC_AM_2036_Option3_018.weg",
        "bew": DATA / "WFBC_AM_2036_Option3_018.bew",
        "out": DATA / "flowbundle_AM_opt3.json",
        "hour_offset": 4,
    },
    ("opt3", "PM"): {
        "weg": DATA / "WFBC_PM_2036_Option3_022.weg",
        "bew": DATA / "WFBC_PM_2036_Option3_022.bew",
        "out": DATA / "flowbundle_PM_opt3.json",
        "hour_offset": 13,
    },
    ("opt3a", "AM"): {
        "weg": DATA / "WFBC_AM_2036_Option3a_002.weg",
        "bew": DATA / "WFBC_AM_2036_Option3a_002.bew",
        "out": DATA / "flowbundle_AM_opt3a.json",
        "hour_offset": 4,
    },
    ("opt3a", "PM"): {
        "weg": DATA / "WFBC_PM_2036_Option3a_019.weg",
        "bew": DATA / "WFBC_PM_2036_Option3a_019.bew",
        "out": DATA / "flowbundle_PM_opt3a.json",
        "hour_offset": 13,
    },
    ("opt3b", "AM"): {
        "weg": DATA / "WFBC_AM_2036_Option3b_018.weg",
        "bew": DATA / "WFBC_AM_2036_Option3b_018.bew",
        "out": DATA / "flowbundle_AM_opt3b.json",
        "hour_offset": 4,
    },
    ("opt3b", "PM"): {
        "weg": DATA / "WFBC_PM_2036_Option3b_012.weg",
        "bew": DATA / "WFBC_PM_2036_Option3b_012.bew",
        "out": DATA / "flowbundle_PM_opt3b.json",
        "hour_offset": 13,
    },
    ("opt4a", "AM"): {
        "weg": DATA / "WFBC_AM_2036_Option4a.weg",
        "bew": DATA / "WFBC_AM_2036_Option4a.bew",
        "out": DATA / "flowbundle_AM_opt4a.json",
        "hour_offset": 4,
    },
    ("opt4a", "PM"): {
        "weg": DATA / "WFBC_PM_2036_Option4a.weg",
        "bew": DATA / "WFBC_PM_2036_Option4a.bew",
        "out": DATA / "flowbundle_PM_opt4a.json",
        "hour_offset": 13,
    },
}


def read_sections(path: Path):
    lines = path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    sections = []
    current = None
    for line in lines:
        if line.startswith("$") and not line.startswith("$VISION"):
            current = {"header": line, "rows": []}
            sections.append(current)
        elif current is not None:
            if not line.strip() or line.startswith("*"):
                continue
            current["rows"].append(line)
    return sections


def parse_float(v: str) -> float:
    if not v:
        return 0.0
    try:
        return float(v)
    except ValueError:
        return 0.0


def interval_label(idx: int, eval_int: int, hour_offset: int) -> str:
    """idx is 1-based interval number."""
    start_sec = (idx - 1) * eval_int
    end_sec = idx * eval_int
    start_h = hour_offset + start_sec / 3600
    end_h = hour_offset + end_sec / 3600

    def fmt(h: float) -> str:
        hh = int(h)
        mm = int(round((h - hh) * 60))
        if mm == 60:
            hh += 1
            mm = 0
        suffix = "am" if hh < 12 or hh == 24 else "pm"
        disp = hh if hh <= 12 else hh - 12
        if disp == 0:
            disp = 12
        return f"{disp}:{mm:02d}{suffix}"

    return f"{fmt(start_h)}-{fmt(end_h)}"


def convert(scenario: str, period: str, cfg: dict) -> None:
    weg_sections = read_sections(cfg["weg"])
    bew_sections = read_sections(cfg["bew"])

    eval_int = 900
    for s in weg_sections:
        if s["header"].startswith("$DYNAMICASSIGNMENT"):
            parts = s["rows"][0].split(";")
            eval_int = int(parts[0])
            break

    edge_sec = next(s for s in weg_sections if s["header"].startswith("$EDGE:NO;FROMNODE"))
    edges = {}
    for row in edge_sec["rows"]:
        parts = row.split(";")
        no = int(parts[0])
        links = [int(x) for x in parts[3].split(",") if x]
        edges[str(no)] = {
            "fromNode": int(parts[1]),
            "toNode": int(parts[2]),
            "links": links,
        }

    # Edge volumes / travel times from .bew (optional layer)
    edge_cost_sec = next(
        (s for s in bew_sections if s["header"].startswith("$EDGE:NO;TRAVTM")),
        None,
    )
    edge_vols = {}
    n_intervals = None
    if edge_cost_sec:
        cols = edge_cost_sec["header"].replace("$EDGE:", "").split(";")
        vol_idxs = [i for i, c in enumerate(cols) if c.startswith("VOLNEW(")]
        trav_idxs = [i for i, c in enumerate(cols) if c.startswith("TRAVTMNEW(")]
        n_intervals = len(vol_idxs)
        for row in edge_cost_sec["rows"]:
            parts = row.split(";")
            no = parts[0]
            edge_vols[no] = {
                "vol": [parse_float(parts[i]) if i < len(parts) else 0.0 for i in vol_idxs],
                "travtm": [parse_float(parts[i]) if i < len(parts) else 0.0 for i in trav_idxs],
            }

    path_sec = next(s for s in weg_sections if s["header"].startswith("$PATH:NO;FROMPARKLOT"))
    cols = path_sec["header"].replace("$PATH:", "").split(";")
    vol_idxs = [i for i, c in enumerate(cols) if re.match(r"VOLNEW\(\d+,ALL\)", c)]
    if n_intervals is None:
        n_intervals = len(vol_idxs)

    parking = set()
    paths = []
    for row in path_sec["rows"]:
        parts = row.split(";")
        if len(parts) < 4:
            continue
        fp = int(parts[1])
        tp = int(parts[2])
        edge_seq = [int(x) for x in parts[3].split(",") if x]
        vols = [parse_float(parts[i]) if i < len(parts) else 0.0 for i in vol_idxs]
        if sum(vols) <= 0:
            continue
        parking.add(fp)
        parking.add(tp)
        paths.append(
            {
                "from": fp,
                "to": tp,
                "edges": edge_seq,
                "vols": [round(v, 3) for v in vols],
            }
        )

    intervals = [
        {
            "index": i,
            "label": interval_label(i, eval_int, cfg["hour_offset"]),
        }
        for i in range(1, n_intervals + 1)
    ]

    out = {
        "scenario": scenario,
        "period": period,
        "evalIntSec": eval_int,
        "hourOffset": cfg["hour_offset"],
        "intervals": intervals,
        "parkingLots": sorted(parking),
        "edges": edges,
        "edgeCosts": edge_vols,
        "paths": paths,
    }

    cfg["out"].write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    size_kb = cfg["out"].stat().st_size / 1024
    print(
        f"{scenario} {period}: paths={len(paths)} edges={len(edges)} lots={len(parking)} "
        f"intervals={n_intervals} -> {cfg['out'].name} ({size_kb:.0f} KB)"
    )


if __name__ == "__main__":
    for (scenario, period), cfg in FILES.items():
        convert(scenario, period, cfg)
