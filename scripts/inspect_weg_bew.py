from pathlib import Path
from collections import Counter

weg = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.weg")
bew = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\WFBC_PM_2036_Option4a_081.bew")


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
            if line.startswith("$"):
                continue
            current["rows"].append(line)
    return sections


print("=== WEG sections ===")
for s in read_sections(weg):
    print(s["header"][:200], "rows=", len(s["rows"]))
    if s["rows"]:
        print(" sample:", s["rows"][0][:220])

print("\n=== BEW sections ===")
for s in read_sections(bew):
    print(s["header"][:200], "rows=", len(s["rows"]))
    if s["rows"]:
        print(" sample:", s["rows"][0][:220])

# Parse park-lot paths
sections = read_sections(weg)
path_sec = next(s for s in sections if s["header"].startswith("$PATH:NO;FROMPARKLOT"))
cols = path_sec["header"].replace("$PATH:", "").split(";")
print("\nPATH cols:", cols)
froms = Counter()
tos = Counter()
vols = []
for row in path_sec["rows"]:
    parts = row.split(";")
    fp, tp = int(parts[1]), int(parts[2])
    froms[fp] += 1
    tos[tp] += 1
    volsum = 0.0
    for v in parts[4:]:
        if v:
            volsum += float(v)
    vols.append(volsum)

print("paths", len(path_sec["rows"]), "unique from", len(froms), "unique to", len(tos))
print("top from", froms.most_common(10))
print("top to", tos.most_common(10))
print("total vol", sum(vols), "max", max(vols) if vols else None, "nonzero", sum(1 for v in vols if v > 0))

# interval count from VOLNEW columns
vol_cols = [c for c in cols if c.startswith("VOLNEW")]
print("interval columns", len(vol_cols), vol_cols[:3], "...", vol_cols[-1] if vol_cols else None)
