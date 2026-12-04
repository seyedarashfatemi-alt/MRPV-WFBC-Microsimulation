"""Analyze Christies inbound OD demand in flowbundle + trax matrices."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

TRAX = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\M000245.trax")
FB = Path(r"C:\Users\ArashFatemi\my-map-app\MRPV\public\data\flowbundle_PM_opt4a.json")
WEG = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")

# From screenshots / chart
ORIGINS = {8, 9, 81, 82, 83, 85, 86, 91, 92, 93, 94, 100045}
DEST = 10
# Option targets (hourly, 2pm-6pm)
OPT3C = {14: 970, 15: 924, 16: 844, 17: 800, 18: 686}  # clock hour -> vol
OPT4A = {14: 1072, 15: 1004, 16: 922, 17: 846, 18: 754}

# Candidate ramp / path links from screenshots
CAND_LINKS = {619, 33, 4181, 3354, 1413, 1, 1689, 571, 842}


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
        edges[no] = {"fromNode": int(parts[1]), "toNode": int(parts[2]), "links": links}
    return edges


def main():
    fb = json.loads(FB.read_text(encoding="utf-8"))
    edges_fb = fb["edges"]
    # edges may be dict keyed by str or list
    print("edges type", type(edges_fb))
    if isinstance(edges_fb, dict):
        sample_k = next(iter(edges_fb))
        print("edge sample", sample_k, edges_fb[sample_k])
    else:
        print("edge sample", edges_fb[0])

    weg_edges = parse_weg_edges(WEG)
    print("weg edges", len(weg_edges))

    # Map edgeNo -> link sequence; find edges containing candidate links
    for link in sorted(CAND_LINKS):
        hits = [eno for eno, e in weg_edges.items() if link in e["links"]]
        print(f"link {link} in {len(hits)} edges: {hits[:12]}")

    # Build edge->links for flowbundle edge ids used in paths
    # paths use edge numbers from .weg
    def path_links(path):
        links = []
        for eno in path["edges"]:
            e = weg_edges.get(int(eno))
            if e:
                links.extend(e["links"])
        return links

    # Find paths from screenshot OD set that use link 619 (likely the on-ramp)
    # and also 4181 (from image 2)
    for key_link in [619, 33, 4181, 1413]:
        od = Counter()
        hour_vols = [0.0] * 24
        npaths = 0
        for p in fb["paths"]:
            links = path_links(p)
            if key_link not in links:
                continue
            npaths += 1
            od[(p["from"], p["to"])] += sum(p["vols"])
            for i, v in enumerate(p["vols"]):
                hour_vols[i] += v
        # Aggregate to clock hours: intervals 1-4 = 1pm hour? 
        # hourOffset?
        print(f"\n=== paths via link {key_link}: {npaths} ===")
        print("hourOffset", fb.get("hourOffset"), "evalIntSec", fb.get("evalIntSec"))
        # 15-min vols -> hourly for intervals corresponding to 2-6pm
        # intervals index 5-8 = 2pm, 9-12=3pm, etc if hourOffset means first interval starts at 1pm
        print("top ODs:", od.most_common(15))
        # group 15-min into hours of 4
        hourly = []
        for h in range(6):  # 1pm..6pm
            s = sum(hour_vols[h * 4 : (h + 1) * 4])
            hourly.append(s)
        print("hourly 1pm-6pm totals via link:", [round(x) for x in hourly])

    # Focus: origins in screenshot, dest 10
    print("\n=== OD origins->10 totals in all paths ===")
    od10 = Counter()
    hour10 = [0.0] * 24
    for p in fb["paths"]:
        if p["to"] != DEST:
            continue
        if p["from"] not in ORIGINS:
            continue
        od10[(p["from"], p["to"])] += sum(p["vols"])
        for i, v in enumerate(p["vols"]):
            hour10[i] += v
    print("OD count", len(od10), "total vol", round(sum(od10.values())))
    print("top", od10.most_common(20))
    hourly = [sum(hour10[h * 4 : (h + 1) * 4]) for h in range(6)]
    print("hourly origins->10:", [round(x) for x in hourly])

    # All paths via 619 with origin filter
    print("\n=== via 619, any OD ===")
    hour_all = [0.0] * 24
    hour_filt = [0.0] * 24
    ods = Counter()
    for p in fb["paths"]:
        links = path_links(p)
        if 619 not in links:
            continue
        for i, v in enumerate(p["vols"]):
            hour_all[i] += v
        if p["from"] in ORIGINS:  # dest any
            for i, v in enumerate(p["vols"]):
                hour_filt[i] += v
            ods[(p["from"], p["to"])] += sum(p["vols"])
    print("hourly all via 619:", [round(sum(hour_all[h*4:(h+1)*4])) for h in range(6)])
    print("hourly ORIGINS via 619:", [round(sum(hour_filt[h*4:(h+1)*4])) for h in range(6)])
    print("OD via 619 from ORIGINS:", len(ods), "top", ods.most_common(20))
    print("dests:", Counter(d for (_, d) in ods.elements() for _ in range(1)))  # wrong
    dest_c = Counter()
    for (o, d), v in ods.items():
        dest_c[d] += v
    print("dest totals:", dest_c.most_common(10))

    # TRAX structure
    text = TRAX.read_text(encoding="utf-8", errors="replace")
    mats = re.findall(r'<matrix no="(\d+)">', text)
    print("\ntrax matrices:", mats)
    for m in re.finditer(r'<matrix no="(\d+)">(.*?)</matrix>', text, re.S):
        no = m.group(1)
        body = m.group(2)
        nval = len(re.findall(r'value="', body))
        print(f"  matrix {no}: values={nval} deleted_blocks={body.count('<deleted>')} modified_blocks={body.count('<modified>')}")


if __name__ == "__main__":
    main()
