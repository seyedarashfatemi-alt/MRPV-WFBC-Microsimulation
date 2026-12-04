"""
Hourly volumes at DCM locations (Opt4a AM/PM).

Served volume from Node turning movements only (no flow-bundle):
  - Diverge approach = sum of turns FROM mainline = through + OFF-ramp
  - Merge approach   = sum of turns TO mainline   = through + ON-ramp
  - Ramp DCMs        = TM on the ramp link
  - Midblock DCMs    = nearest same-direction merge/diverge approach

Node TM is 50% demand → TM_SCALE=2 (same as Map.jsx).
Latent: DEMLATENT allocated via path shares onto the volume links used.
Demand = served + latent.
"""
from __future__ import annotations

import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path

DATA = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data")
OUT_DIR = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)")
INPX = Path(
    r"C:\Users\ArashFatemi\Downloads\WF10.36\WFU - 2036 Option 4a Testing - 20261107"
    r"\WFU - 2036 Option 4a Testing - 20261107\PM_Peak.inpx"
)
WEG_AM = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_AM_2036_Option4a_094.weg")
WEG_PM = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
FB_AM = DATA / "flowbundle_AM_opt4a.json"
FB_PM = DATA / "flowbundle_PM_opt4a.json"
ZONES_AM = DATA / "Zones_Lots_AM_opt4a.txt"
ZONES_PM = DATA / "Zones_Lots_PM_opt4a.txt"
LINKS = DATA / "Links_Opt4a.txt"
NODE_AM = DATA / "Node_AM_Opt4a.txt"
NODE_PM = DATA / "Node_PM_Opt4a.txt"

TM_SCALE = 2.0
SNAP_M = 400.0

DCM_DEFS = [
    (85, "EB - WF Coburns", [85, 86], (144.5435074745, -37.6876384316)),
    (87, "EB - Coburns Ferris", [87, 88], (144.5845937937, -37.6938220718)),
    (89, "EB - Ferris Leakes", [89, 90, 414], (144.6281772024, -37.7072053638)),
    (91, "EB - Leakes Hopkin", [91, 92, 399], (144.6729093322, -37.7353560382)),
    (93, "EB - Hopkin Ballarat", [93, 94, 383, 398], (144.7143807198, -37.7487687128)),
    (95, "EB - Ballarat Chisholm", [95, 96], (144.7448330436, -37.7577226557)),
    (99, "EB - WF M80", [99, 403], (144.7452677327, -37.7691458348)),
    (101, "WB - WF M80", [101, 102], (144.7450746182, -37.7692321920)),
    (103, "WB - Ballarat Hopkins", [103, 104, 382, 397], (144.7142636620, -37.7490794427)),
    (105, "WB - Hopkins Leakes", [105, 106, 400], (144.6727335217, -37.7356366279)),
    (107, "WB - Leakes Ferris", [108, 401, 415], (144.6278816797, -37.7074828856)),
    (109, "WB - Ferris Coburns", [109, 110], (144.5844965109, -37.6940758294)),
    (111, "WB - WF Coburns", [111, 112], (144.5434787883, -37.6878919720)),
    (113, "WB - WF Chisholm", [113, 114], (144.7458353317, -37.7584210351)),
    (115, "NB - Christie Ballarat", [115], (144.7392517145, -37.7618597108)),
    (116, "NB - WF Ramp Ballarat", [116, 117], (144.7395529888, -37.7571416282)),
    (118, "NB - Ballarat Caroline Spring", [118, 119], (144.7397838464, -37.7543508880)),
    (120, "SB - Ballarat Caroline Spring", [120, 121], (144.7399001753, -37.7543612147)),
    (122, "SB - WF Ramp Ballarat", [122, 123], (144.7396800452, -37.7571467380)),
    (124, "SB - Christie Ballarat", [124], (144.7392961912, -37.7618693880)),
    (384, "EB - Christies Ballarat", [384, 396], (144.7370508802, -37.7583542251)),
    (386, "WB - Christies Ballarat", [387, 395], (144.7368724805, -37.7584134461)),
    (775, "WB - Robinsons M80", [406, 407], (144.7635440988, -37.7978731233)),
    (776, "EB - Robinsons M80", [404, 405], (144.7635585705, -37.7976880520)),
    (777, "Christies Start Ramp", [417, 418], (144.7400549645, -37.7592841048)),
    (778, "Christies End Ramp", [419, 420], (144.7406356720, -37.7627614844)),
    (779, "Christies Before Merge", [421, 422], (144.7404030332, -37.7628482639)),
    (780, "Christies After Merge", [423, 424], (144.7426913448, -37.7657941287)),
    (781, "Robinsons Start Ramp", [425, 426], (144.7534019012, -37.7948618083)),
    (782, "Robinsons End Ramp", [427, 428], (144.7552876767, -37.7963788654)),
    (783, "Robinsons Before Merge", [429, 430], (144.7552503890, -37.7965148577)),
    (784, "Robinsons After Merge", [431, 432], (144.7592481218, -37.7973480650)),
]

M_PER_DEG_LAT = 111320.0
M_PER_DEG_LON = 111320.0 * math.cos(math.radians(-37.73))


def ampm(h: int) -> str:
    if h == 0:
        return "12am"
    if h < 12:
        return f"{h}am"
    if h == 12:
        return "12pm"
    return f"{h - 12}pm"


def to_xy(lon, lat):
    return lon * M_PER_DEG_LON, lat * M_PER_DEG_LAT


def parse_linestring(wkt: str):
    m = re.search(r"LINESTRING\((.+)\)", wkt or "")
    if not m:
        return []
    return [(float(a), float(b)) for part in m.group(1).split(",") for a, b in [part.strip().split()]]


def dist_point_to_poly(pt, poly):
    if len(poly) < 2:
        return 1e18
    px, py = to_xy(*pt)
    best = 1e18
    for i in range(len(poly) - 1):
        ax, ay = to_xy(*poly[i])
        bx, by = to_xy(*poly[i + 1])
        abx, aby = bx - ax, by - ay
        apx, apy = px - ax, py - ay
        ab2 = abx * abx + aby * aby
        t = 0.0 if ab2 < 1e-12 else max(0.0, min(1.0, (apx * abx + apy * aby) / ab2))
        best = min(best, math.hypot(px - (ax + t * abx), py - (ay + t * aby)))
    return best


def bearing_dir(poly):
    if len(poly) < 2:
        return None
    ax, ay = to_xy(*poly[0])
    bx, by = to_xy(*poly[-1])
    b = math.degrees(math.atan2(by - ay, bx - ax)) % 360
    if 45 <= b < 135:
        return "N"
    if 135 <= b < 225:
        return "W"
    if 225 <= b < 315:
        return "S"
    return "E"


def name_dir(name: str):
    n = name.upper()
    for k, v in (("EB", "E"), ("WB", "W"), ("NB", "N"), ("SB", "S")):
        if n.startswith(k):
            return v
    return None


def dcm_kind(name: str) -> str:
    n = name.upper()
    if "AFTER MERGE" in n:
        return "after_merge"
    if "BEFORE MERGE" in n:
        return "before_merge"
    if "START RAMP" in n or "END RAMP" in n or "WF RAMP" in n or n.endswith("RAMP"):
        return "ramp"
    return "mainline"


def is_fw_name(name: str) -> bool:
    n = (name or "").lower()
    return any(k in n for k in ("western fwy", "western hwy", "deer park"))


def load_point_links(inpx: Path) -> dict[int, int]:
    text = inpx.read_text(encoding="utf-8", errors="replace")
    pts = {}
    for m in re.finditer(r"<dataCollectionPoint([^/]*?)/>", text):
        attrs = m.group(1)
        no = re.search(r'no="(\d+)"', attrs)
        lane = re.search(r'lane="([^"]+)"', attrs)
        if no and lane:
            pts[int(no.group(1))] = int(lane.group(1).split()[0])
    return pts


def load_links(path: Path):
    links = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("$"):
            continue
        parts = line.split("\t")
        if len(parts) < 8:
            continue
        try:
            no = int(parts[0])
        except ValueError:
            continue
        poly = parse_linestring(parts[7])
        if len(poly) >= 2:
            links[no] = {"poly": poly, "dir": bearing_dir(poly), "name": parts[1] or ""}
    return links


def parse_weg_edges(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    edges = {}
    mode = None
    for line in text.splitlines():
        if line.startswith("$EDGE:"):
            mode = "edge"
            continue
        if line.startswith("$"):
            mode = None
            continue
        if mode != "edge" or not line.strip() or line.startswith("*"):
            continue
        parts = line.split(";")
        if len(parts) >= 4:
            edges[int(parts[0])] = [int(x) for x in parts[3].split(",") if x.strip()]
    return edges


def parse_node(path: Path, period: str):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    header = next(L for L in lines if L.startswith("$MOVEMENTEVALUATION"))
    cols = header.split("\t")

    def find(s):
        for i, c in enumerate(cols):
            if c.endswith(s) or c == s:
                return i
        raise KeyError(s)

    i_time = find("TIMEINT")
    i_from = find("MOVEMENT\\FROMLINK")
    i_to = find("MOVEMENT\\TOLINK")
    i_vehs = find("VEHS(ALL)")

    from_vols = defaultdict(lambda: defaultdict(float))
    to_vols = defaultdict(lambda: defaultdict(float))
    # pair totals / hourly for merge/diverge detection
    pair_tot = defaultdict(float)
    pair_hourly = defaultdict(lambda: defaultdict(float))  # (frm,to) -> tint -> v
    tints = set()
    eval_ids = set()
    for line in lines:
        if not line or line.startswith("$"):
            continue
        p = line.split("\t")
        if len(p) <= i_vehs:
            continue
        frm, to = p[i_from], p[i_to]
        if not frm or not to:
            continue
        tint = p[i_time]
        tints.add(tint)
        try:
            v = float(p[i_vehs] or 0)
            fi, ti = int(frm), int(to)
        except ValueError:
            continue
        from_vols[frm][tint] += v
        to_vols[to][tint] += v
        pair_tot[(fi, ti)] += v
        pair_hourly[(fi, ti)][tint] += v
        eval_ids.add(frm)
        eval_ids.add(to)

    sim_start = 3 if period == "AM" else 13
    tint_labels = []
    for t in sorted(tints, key=lambda x: int(x.split("-")[0])):
        clock = sim_start + int(t.split("-")[0]) // 3600
        tint_labels.append((t, f"{ampm(clock)}-{ampm(clock + 1)}", clock))
    return from_vols, to_vols, tint_labels, eval_ids, pair_tot, pair_hourly


def link_hourly(side_vols, link_ids, tint_labels):
    hour = {lab: 0.0 for _, lab, _ in tint_labels}
    tot = 0.0
    for L in link_ids:
        for t, lab, _ in tint_labels:
            v = side_vols.get(str(L), {}).get(t, 0.0)
            hour[lab] += v
            tot += v
    return hour, tot


def build_junctions(pair_tot, geoms):
    """Return merge (TO thru+ON) and diverge (FROM thru+OFF) junction records."""
    from_dests = defaultdict(lambda: defaultdict(float))
    to_srcs = defaultdict(lambda: defaultdict(float))
    for (frm, to), v in pair_tot.items():
        from_dests[frm][to] += v
        to_srcs[to][frm] += v

    merges = []
    diverges = []
    for to, srcs in to_srcs.items():
        g = geoms.get(to)
        if not g or not is_fw_name(g["name"]):
            continue
        fw = {f: v for f, v in srcs.items() if is_fw_name(geoms.get(f, {}).get("name", ""))}
        nfw = {f: v for f, v in srcs.items() if f not in fw}
        if not fw or not nfw:
            continue
        merges.append(
            {
                "kind": "merge",
                "link": to,
                "dir": g["dir"],
                "poly": g["poly"],
                "name": g["name"],
                "thru": sum(fw.values()),
                "ramp": sum(nfw.values()),
                "total": sum(srcs.values()),
                "fw_links": sorted(fw),
                "ramp_links": sorted(nfw),
            }
        )
    for frm, dests in from_dests.items():
        g = geoms.get(frm)
        if not g or not is_fw_name(g["name"]):
            continue
        fw = {t: v for t, v in dests.items() if is_fw_name(geoms.get(t, {}).get("name", ""))}
        nfw = {t: v for t, v in dests.items() if t not in fw}
        if not fw or not nfw:
            continue
        diverges.append(
            {
                "kind": "diverge",
                "link": frm,
                "dir": g["dir"],
                "poly": g["poly"],
                "name": g["name"],
                "thru": sum(fw.values()),
                "ramp": sum(nfw.values()),
                "total": sum(dests.values()),
                "fw_links": sorted(fw),
                "ramp_links": sorted(nfw),
            }
        )
    return merges, diverges


def junction_centroid(j):
    poly = j["poly"]
    return (
        sum(p[0] for p in poly) / len(poly),
        sum(p[1] for p in poly) / len(poly),
    )


def nearest_junction(xy, want_dir, junctions, max_m=SNAP_M):
    scored = []
    for j in junctions:
        if want_dir and j["dir"] and j["dir"] != want_dir:
            continue
        d = dist_point_to_poly(xy, j["poly"])
        if d <= max_m:
            scored.append((d, j))
    scored.sort(key=lambda x: x[0])
    return scored[0] if scored else None


def compatible_dirs(want_dir: str | None) -> set[str] | None:
    """EB freeway turns SE onto Deer Park — treat E/S as EB, W/N as WB."""
    if not want_dir:
        return None
    if want_dir == "E":
        return {"E", "S"}
    if want_dir == "W":
        return {"W", "N"}
    return {want_dir}


def nearest_junction_by_lon(
    xy,
    want_dir,
    junctions,
    prefer_names=None,
    lat_weight=0.5,
    pick_max_vol=False,
    max_dist_m=3500.0,
):
    """Pick junction by corridor distance; optionally the highest thru+ramp nearby."""
    prefer_names = prefer_names or ()
    ok_dirs = compatible_dirs(want_dir)
    scored = []
    for j in junctions:
        if ok_dirs and j.get("dir") and j["dir"] not in ok_dirs:
            continue
        clon, clat = junction_centroid(j)
        dlon = abs(clon - xy[0]) * M_PER_DEG_LON
        dlat = abs(clat - xy[1]) * M_PER_DEG_LAT
        dist = math.hypot(dlon, dlat)
        if dist > max_dist_m:
            continue
        score = dlon + lat_weight * dlat
        nm = (j.get("name") or "").lower()
        if prefer_names:
            if any(p in nm for p in prefer_names):
                score *= 0.55
            else:
                score += 1200.0
        scored.append((score, dist, j))
    if not scored:
        # retry without dir filter
        for j in junctions:
            clon, clat = junction_centroid(j)
            dlon = abs(clon - xy[0]) * M_PER_DEG_LON
            dlat = abs(clat - xy[1]) * M_PER_DEG_LAT
            dist = math.hypot(dlon, dlat)
            if dist > max_dist_m:
                continue
            scored.append((dlon + lat_weight * dlat, dist, j))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0])
    if pick_max_vol:
        # among nearest cluster (within 1.2 km of best score distance), take max volume
        best_dist = scored[0][1]
        cluster = [j for _s, dist, j in scored if dist <= best_dist + 1200.0]
        j = max(cluster, key=lambda x: x["total"])
        return (0.0, best_dist, j)
    return scored[0]


def on_ramp_hourly(j, pair_hourly, tint_labels):
    """ON-ramp only into a merge (= sum of non-FW sources)."""
    hour = {lab: 0.0 for _, lab, _ in tint_labels}
    for rl in j["ramp_links"]:
        for t, lab, _ in tint_labels:
            hour[lab] += pair_hourly.get((rl, j["link"]), {}).get(t, 0.0)
    return hour, "ON_ramp", list(j["ramp_links"]), sum(hour.values())


def off_ramp_hourly(j, pair_hourly, tint_labels):
    """OFF-ramp only from a diverge."""
    hour = {lab: 0.0 for _, lab, _ in tint_labels}
    for rl in j["ramp_links"]:
        for t, lab, _ in tint_labels:
            hour[lab] += pair_hourly.get((j["link"], rl), {}).get(t, 0.0)
    return hour, "OFF_ramp", list(j["ramp_links"]), sum(hour.values())


def junction_hourly(j, from_vols, to_vols, tint_labels):
    """Hourly thru+ramp at a merge (TO side) or diverge (FROM side)."""
    hour = {lab: 0.0 for _, lab, _ in tint_labels}
    if j["kind"] == "merge":
        # all movements TO the outbound mainline = through + ON
        for t, lab, _ in tint_labels:
            hour[lab] += to_vols.get(str(j["link"]), {}).get(t, 0.0)
        used = [j["link"]]
        side = "TOLINK_thru+ON"
    else:
        # all movements FROM the inbound mainline = through + OFF
        for t, lab, _ in tint_labels:
            hour[lab] += from_vols.get(str(j["link"]), {}).get(t, 0.0)
        used = [j["link"]]
        side = "FROMLINK_thru+OFF"
    return hour, side, used, sum(hour.values())


def before_merge_hourly(j, pair_hourly, tint_labels):
    """Mainline before on-ramp = FW sources only into the merge link."""
    hour = {lab: 0.0 for _, lab, _ in tint_labels}
    for fl in j["fw_links"]:
        for t, lab, _ in tint_labels:
            hour[lab] += pair_hourly.get((fl, j["link"]), {}).get(t, 0.0)
    return hour, "TOLINK_thru_only", list(j["fw_links"]), sum(hour.values())


def parse_origin_latent(path: Path) -> dict[int, float]:
    out: dict[int, float] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.startswith("$") or line.startswith("*"):
            continue
        cols = line.split("\t")
        if len(cols) < 6:
            continue
        try:
            lot = int(float(cols[0]))
            relflow = float(cols[4] or 0)
            latent = float(cols[5] or 0)
        except ValueError:
            continue
        if latent <= 0 or abs(relflow - 1.0) > 0.05:
            continue
        out[lot] = out.get(lot, 0.0) + latent
    return out


def slots_to_hourly(slots: list[float], hour_offset: int, node_hours: list[str]) -> dict[str, float]:
    hourly = {lab: 0.0 for lab in node_hours}
    for lab in node_hours:
        start = lab.split("-")[0]
        if start.endswith("am"):
            clock = 0 if start == "12am" else int(start[:-2])
        elif start.endswith("pm"):
            h = int(start[:-2])
            clock = 12 if h == 12 else h + 12
        else:
            continue
        base = (clock - hour_offset) * 4
        if 0 <= base < len(slots):
            hourly[lab] = sum(slots[base : base + 4])
    return hourly


def latent_link_hourly(fb, weg_edges, origin_latent, link_ids, node_hours, period):
    if not origin_latent or not link_ids:
        return {lab: 0.0 for lab in node_hours}
    hour_offset = int(fb.get("hourOffset", 13 if period == "PM" else 3))
    target = set(link_ids)
    edge_hit = {eno for eno, links in weg_edges.items() if target.intersection(links)}
    if not edge_hit:
        return {lab: 0.0 for lab in node_hours}
    assigned_by_from: dict[int, float] = defaultdict(float)
    for p in fb["paths"]:
        assigned_by_from[int(p["from"])] += sum(p["vols"])
    n_int = max((len(p["vols"]) for p in fb["paths"]), default=24)
    slots = [0.0] * n_int
    for p in fb["paths"]:
        frm = int(p["from"])
        lat = origin_latent.get(frm, 0.0)
        if lat <= 0:
            continue
        assigned = assigned_by_from.get(frm, 0.0)
        if assigned <= 0:
            continue
        if not edge_hit.intersection(int(e) for e in p["edges"]):
            continue
        # FB path vols are from the same 50% Node world as TM; DEMLATENT is in
        # absolute (full) vehicles — divide by TM_SCALE so latent is not ~2x.
        scale = lat / (assigned * TM_SCALE)
        for i, v in enumerate(p["vols"]):
            if i < n_int and v:
                slots[i] += v * scale
    return slots_to_hourly(slots, hour_offset, node_hours)


def resolve_served(
    d, from_vols, to_vols, tint_labels, merges, diverges, pair_hourly, geoms
):
    """Return hour, side, used_links, source, raw_total for one DCM."""
    kind = dcm_kind(d["name"])
    node_hours = [lab for _, lab, _ in tint_labels]
    geoms_ref = geoms

    # Ramp DCM: TM on own link; End Ramp falls back to ON into nearest merge
    if kind == "ramp":
        hour_f, tot_f = link_hourly(from_vols, d["links"], tint_labels)
        hour_t, tot_t = link_hourly(to_vols, d["links"], tint_labels)
        if max(tot_f, tot_t) > 0:
            if tot_t >= tot_f:
                return hour_t, "TOLINK_ramp", list(d["links"]), "TM_ramp", tot_t
            return hour_f, "FROMLINK_ramp", list(d["links"]), "TM_ramp", tot_f
        # End / connector ramp with no eval: use ON or OFF at nearest junction
        hit = nearest_junction_by_lon(d["xy"], d["dir"], merges)
        if hit and "END RAMP" in d["name"].upper():
            _score, _dlon, j = hit
            hour, side, used, tot = on_ramp_hourly(j, pair_hourly, tint_labels)
            return hour, side, used, f"TM_ON@{j['link']}", tot
        if "WF RAMP" in d["name"].upper():
            hit = nearest_junction_by_lon(
                d["xy"],
                None,
                diverges,
                prefer_names=("deer park", "western fwy"),
                lat_weight=1.2,
            )
            if hit:
                _score, _dlon, j = hit
                hour, side, used, tot = off_ramp_hourly(j, pair_hourly, tint_labels)
                if tot > 0:
                    return hour, side, used, f"TM_OFF@{j['link']}", tot
            hit = nearest_junction_by_lon(
                d["xy"],
                None,
                merges,
                prefer_names=("deer park", "western fwy"),
                lat_weight=1.2,
            )
            if hit:
                _score, _dlon, j = hit
                hour, side, used, tot = on_ramp_hourly(j, pair_hourly, tint_labels)
                if tot > 0:
                    return hour, side, used, f"TM_ON@{j['link']}", tot

    # After merge: nearest merge TO = through + ON
    if kind == "after_merge":
        hit = nearest_junction_by_lon(d["xy"], d["dir"], merges)
        if hit:
            _score, _dlon, j = hit
            hour, side, used, tot = junction_hourly(j, from_vols, to_vols, tint_labels)
            return hour, side, used, f"TM_merge+ON@{j['link']}", tot

    # Before merge: FW through only into nearest merge
    if kind == "before_merge":
        hit = nearest_junction_by_lon(d["xy"], d["dir"], merges)
        if hit:
            _score, _dlon, j = hit
            hour, side, used, tot = before_merge_hourly(j, pair_hourly, tint_labels)
            return hour, side, used, f"TM_merge_thru@{j['link']}", tot
        hour, tot = link_hourly(from_vols, d["links"], tint_labels)
        if tot > 0:
            return hour, "FROMLINK", list(d["links"]), "TM_inpx", tot

    # Freeway mainline DCMs only (not Ballarat Rd arterials / Christies local)
    nu = d["name"].upper()
    # "WF Chisholm" is Western Freeway — do not treat as Ballarat Rd local
    is_local = (
        any(
            k in nu
            for k in (
                "CHRISTIE",
                "CAROLINE",
                "BALLARAT CHISHOLM",
                "BALLARAT CAROLINE",
                "CHRISTIES BALLARAT",
            )
        )
        and "WF " not in nu
    )
    is_fw_dcm = (not is_local) and (
        any(is_fw_name(geoms_ref.get(L, {}).get("name", "")) for L in d["links"])
        or any(
            k in nu
            for k in (
                "WF ",
                "M80",
                "ROBINSONS",
                "HOPKIN",
                "LEAKE",
                "FERRIS",
                "COBURN",
                "BALLARAT HOPKIN",
            )
        )
    )

    if is_fw_dcm and kind == "mainline":
        for j in merges:
            if j["link"] in d["links"]:
                hour, side, used, tot = junction_hourly(j, from_vols, to_vols, tint_labels)
                return hour, side, used, f"TM_merge+ON@{j['link']}", tot
        for j in diverges:
            if j["link"] in d["links"]:
                hour, side, used, tot = junction_hourly(j, from_vols, to_vols, tint_labels)
                return hour, side, used, f"TM_diverge+OFF@{j['link']}", tot

        pool = list(merges) + list(diverges)
        is_m80 = any(k in nu for k in ("M80", "ROBINSONS", "DEER"))
        if is_m80:
            prefer = ("deer park", "western fwy")
            lat_w = 1.0
        else:
            prefer = ("western fwy", "western hwy")
            lat_w = 0.45
        # Drop Ballarat Rd junctions for freeway screenlines
        pool = [
            j
            for j in pool
            if "ballarat" not in (j.get("name") or "").lower()
            or "deer park" in (j.get("name") or "").lower()
        ]

        # M80 / Robinsons: prefer nearest junction when it is within 15% of the
        # cluster max (avoids PM picking a farther high-volume merge).
        if is_m80:
            hit = nearest_junction_by_lon(
                d["xy"],
                d["dir"],
                pool,
                prefer_names=prefer,
                lat_weight=lat_w,
                pick_max_vol=False,
                max_dist_m=4000.0,
            )
            if hit:
                _score, dist0, j0 = hit
                # consider nearby alternatives; keep nearest unless clearly low
                hit_max = nearest_junction_by_lon(
                    d["xy"],
                    d["dir"],
                    pool,
                    prefer_names=prefer,
                    lat_weight=lat_w,
                    pick_max_vol=True,
                    max_dist_m=4000.0,
                )
                j = j0
                if hit_max and hit_max[2]["total"] > j0["total"] * 1.15:
                    # only jump if max is >15% higher
                    j = hit_max[2]
                hour, side, used, tot = junction_hourly(
                    j, from_vols, to_vols, tint_labels
                )
                tag = "merge+ON" if j["kind"] == "merge" else "diverge+OFF"
                return hour, side, used, f"TM_{tag}@{j['link']}", tot

        # Hopkin–Ballarat: pin EB to Ballarat diverge@949 / Hopkins merge@287127
        # (~21k AM). WB diverge@224 is only ~10k AM; when WB is far below the
        # opposing EB mainline at this screenline, use that EB diverge volume.
        hopkin_ballarat = any(
            k in nu for k in ("HOPKIN BALLARAT", "BALLARAT HOPKIN", "HOPKINS BALLARAT")
        )
        if hopkin_ballarat:
            prefer_links = {949, 287127, 228, 224, 417}
            pinned = [j for j in pool if j["link"] in prefer_links]
            ok_dirs = compatible_dirs(d["dir"])
            same = [
                j
                for j in pinned
                if not ok_dirs or not j.get("dir") or j["dir"] in ok_dirs
            ]
            opp = [j for j in pinned if j not in same]
            # Prefer diverge@949 over merge when EB volumes are within 5%
            def _pick(cands):
                if not cands:
                    return None
                best = max(cands, key=lambda x: x["total"])
                for j in cands:
                    if j["link"] == 949 and j["total"] >= 0.95 * best["total"]:
                        return j
                return best

            j_same = _pick(same)
            j_opp = _pick(opp)
            if (
                j_same
                and j_opp
                and d["dir"] in ("W", "N")
                and j_same["total"] < 0.7 * j_opp["total"]
            ):
                j = j_opp
            else:
                j = j_same or j_opp
            if j:
                hour, side, used, tot = junction_hourly(
                    j, from_vols, to_vols, tint_labels
                )
                tag = "merge+ON" if j["kind"] == "merge" else "diverge+OFF"
                return hour, side, used, f"TM_{tag}@{j['link']}", tot

        # Prefer direction-compatible junction with largest thru+ramp nearby
        # (avoids picking a low off-ramp diverge when a merge approach is the mainline).
        hit = nearest_junction_by_lon(
            d["xy"],
            d["dir"],
            pool,
            prefer_names=prefer,
            lat_weight=lat_w,
            pick_max_vol=True,
            max_dist_m=4000.0,
        )
        if hit:
            _score, _dlon, j = hit
            hour, side, used, tot = junction_hourly(j, from_vols, to_vols, tint_labels)
            tag = "merge+ON" if j["kind"] == "merge" else "diverge+OFF"
            return hour, side, used, f"TM_{tag}@{j['link']}", tot

    # Ballarat Rd screenlines (not Western Freeway "WF Chisholm")
    if kind == "mainline" and "WF " not in nu and any(
        k in nu for k in ("CHRISTIES BALLARAT", "BALLARAT CHISHOLM")
    ):
        ball = [
            j
            for j in list(merges) + list(diverges)
            if "ballarat" in (j.get("name") or "").lower()
        ]
        hit = nearest_junction_by_lon(
            d["xy"], d["dir"], ball, pick_max_vol=True, max_dist_m=2500.0
        ) if ball else None
        if hit:
            _score, _dlon, j = hit
            hour, side, used, tot = junction_hourly(j, from_vols, to_vols, tint_labels)
            tag = "merge+ON" if j["kind"] == "merge" else "diverge+OFF"
            return hour, side, used, f"TM_{tag}@{j['link']}", tot

    # Arterial / local: inpx TM or snap to nearest evaluated approach
    hour_f, tot_f = link_hourly(from_vols, d["links"], tint_labels)
    hour_t, tot_t = link_hourly(to_vols, d["links"], tint_labels)
    if tot_f > 0 or tot_t > 0:
        if tot_t >= tot_f:
            return hour_t, "TOLINK", list(d["links"]), "TM_inpx", tot_t
        return hour_f, "FROMLINK", list(d["links"]), "TM_inpx", tot_f

    scored = []
    for lid in set(list(from_vols.keys()) + list(to_vols.keys())):
        try:
            n = int(lid)
        except ValueError:
            continue
        g = geoms_ref.get(n)
        if not g:
            continue
        # avoid snapping arterials onto freeway merges
        if is_fw_name(g["name"]) and not is_fw_dcm:
            continue
        dist = dist_point_to_poly(d["xy"], g["poly"])
        if dist > SNAP_M:
            continue
        if d["dir"] and g["dir"] and g["dir"] != d["dir"]:
            continue
        scored.append((dist, n))
    scored.sort()
    if scored:
        used = [scored[0][1]]
        hour_f, tot_f = link_hourly(from_vols, used, tint_labels)
        hour_t, tot_t = link_hourly(to_vols, used, tint_labels)
        if tot_t >= tot_f:
            return hour_t, "TOLINK", used, f"TM_snap@{used[0]}", tot_t
        return hour_f, "FROMLINK", used, f"TM_snap@{used[0]}", tot_f

    empty = {lab: 0.0 for lab in node_hours}
    return empty, "", list(d["links"]), "NO_MATCH", 0.0


def main():
    pts = load_point_links(INPX)
    geoms = load_links(LINKS)
    weg_am = parse_weg_edges(WEG_AM) if WEG_AM.exists() else {}
    weg_pm = parse_weg_edges(WEG_PM) if WEG_PM.exists() else {}
    fb_am = json.loads(FB_AM.read_text(encoding="utf-8"))
    fb_pm = json.loads(FB_PM.read_text(encoding="utf-8"))
    lat_am = parse_origin_latent(ZONES_AM)
    lat_pm = parse_origin_latent(ZONES_PM)

    resolved = []
    for no, name, point_nos, xy in DCM_DEFS:
        links = sorted({pts[p] for p in point_nos if p in pts})
        resolved.append(
            {
                "no": no,
                "name": name,
                "points": point_nos,
                "links": links,
                "xy": xy,
                "dir": name_dir(name),
                "kind": dcm_kind(name),
            }
        )
        print(f"DCM {no:3d} {name:32s} kind={dcm_kind(name):12s} links={links}")

    all_rows = []
    for period, node_path, fb, weg, origin_latent in [
        ("AM", NODE_AM, fb_am, weg_am, lat_am),
        ("PM", NODE_PM, fb_pm, weg_pm, lat_pm),
    ]:
        from_vols, to_vols, tint_labels, eval_ids, pair_tot, pair_hourly = parse_node(
            node_path, period
        )
        merges, diverges = build_junctions(pair_tot, geoms)
        node_hours = [lab for _, lab, _ in tint_labels]
        print(
            f"\n{period} hours={node_hours} merges={len(merges)} diverges={len(diverges)}"
        )

        for d in resolved:
            hour, side, used, source, tot = resolve_served(
                d,
                from_vols,
                to_vols,
                tint_labels,
                merges,
                diverges,
                pair_hourly,
                geoms,
            )
            hour = {lab: hour.get(lab, 0.0) * TM_SCALE for lab in node_hours}
            latent_h = latent_link_hourly(fb, weg, origin_latent, used, node_hours, period)
            demand_h = {lab: hour.get(lab, 0.0) + latent_h.get(lab, 0.0) for lab in node_hours}

            row = {
                "period": period,
                "dcm_no": d["no"],
                "name": d["name"],
                "inpx_links": ",".join(map(str, d["links"])),
                "volume_links": ",".join(map(str, used)),
                "source": source,
                "tm_side": side,
            }
            for lab in node_hours:
                row[f"served_{lab}"] = round(hour.get(lab, 0.0), 1)
                row[f"latent_{lab}"] = round(latent_h.get(lab, 0.0), 1)
                row[lab] = round(demand_h.get(lab, 0.0), 1)
            row["served_total"] = round(sum(hour.values()), 1)
            row["latent_total"] = round(sum(latent_h.values()), 1)
            row["total"] = round(sum(demand_h.values()), 1)
            all_rows.append(row)
            hrs = " ".join(f"{lab}={row[lab]:.0f}" for lab in node_hours)
            print(
                f"  {d['no']:3d} {source:28s} used={str(used):20s} "
                f"served={row['served_total']:7.0f} latent={row['latent_total']:6.0f} "
                f"demand={row['total']:7.0f}  {hrs}"
            )

    hour_union = []
    for r in all_rows:
        for k in r:
            if ("am-" in k or "pm-" in k) and not k.startswith(("served_", "latent_")) and k not in hour_union:
                hour_union.append(k)
    fields = [
        "period",
        "dcm_no",
        "name",
        "inpx_links",
        "volume_links",
        "source",
        "tm_side",
    ]
    for lab in hour_union:
        fields.extend([f"served_{lab}", f"latent_{lab}", lab])
    fields.extend(["served_total", "latent_total", "total"])
    out1 = OUT_DIR / "DCM_hourly_Opt4a.csv"
    with out1.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_rows)

    am_labels = [lab for _, lab, _ in parse_node(NODE_AM, "AM")[2]]
    pm_labels = [lab for _, lab, _ in parse_node(NODE_PM, "PM")[2]]
    by = {(r["dcm_no"], r["period"]): r for r in all_rows}
    wide_fields = [
        "dcm_no",
        "name",
        "inpx_links",
        "source_AM",
        "source_PM",
        "volume_links_AM",
        "volume_links_PM",
    ]
    for lab in am_labels:
        wide_fields.extend([f"AM_served_{lab}", f"AM_latent_{lab}", f"AM_{lab}"])
    wide_fields.extend(["AM_served_total", "AM_latent_total", "AM_total"])
    for lab in pm_labels:
        wide_fields.extend([f"PM_served_{lab}", f"PM_latent_{lab}", f"PM_{lab}"])
    wide_fields.extend(["PM_served_total", "PM_latent_total", "PM_total"])

    wide = []
    for no, name, _, _ in DCM_DEFS:
        am, pm = by[(no, "AM")], by[(no, "PM")]
        wr = {
            "dcm_no": no,
            "name": name,
            "inpx_links": am["inpx_links"],
            "source_AM": am["source"],
            "source_PM": pm["source"],
            "volume_links_AM": am["volume_links"],
            "volume_links_PM": pm["volume_links"],
            "AM_served_total": am["served_total"],
            "AM_latent_total": am["latent_total"],
            "AM_total": am["total"],
            "PM_served_total": pm["served_total"],
            "PM_latent_total": pm["latent_total"],
            "PM_total": pm["total"],
        }
        for lab in am_labels:
            wr[f"AM_served_{lab}"] = am.get(f"served_{lab}", "")
            wr[f"AM_latent_{lab}"] = am.get(f"latent_{lab}", "")
            wr[f"AM_{lab}"] = am.get(lab, "")
        for lab in pm_labels:
            wr[f"PM_served_{lab}"] = pm.get(f"served_{lab}", "")
            wr[f"PM_latent_{lab}"] = pm.get(f"latent_{lab}", "")
            wr[f"PM_{lab}"] = pm.get(lab, "")
        wide.append(wr)

    out2 = OUT_DIR / "DCM_hourly_Opt4a_wide.csv"
    with out2.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=wide_fields)
        w.writeheader()
        w.writerows(wide)

    print(f"\nWrote {out1}")
    print(f"Wrote {out2}")


if __name__ == "__main__":
    main()
