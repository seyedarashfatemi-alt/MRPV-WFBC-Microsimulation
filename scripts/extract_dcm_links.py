import re
from pathlib import Path

inpx = Path(
    r"C:\Users\ArashFatemi\Downloads\20240228 - 2041_T4124_Microsimulation Model - AM Peak"
    r"\WFBC_T4124_20240228\20240228 - 2041 T4124.inpx"
)
text = inpx.read_text(encoding="utf-8", errors="replace")

pts = {}
for m in re.finditer(r"<dataCollectionPoint([^/]*?)/>", text):
    attrs = m.group(1)
    no = re.search(r'no="(\d+)"', attrs)
    lane = re.search(r'lane="([^"]+)"', attrs)
    name = re.search(r'name="([^"]*)"', attrs)
    pos = re.search(r'pos="([^"]+)"', attrs)
    if no and lane:
        link = int(lane.group(1).split()[0])
        pts[int(no.group(1))] = {
            "link": link,
            "lane": lane.group(1),
            "name": name.group(1) if name else "",
            "pos": pos.group(1) if pos else "",
        }

need = [
    85, 86, 87, 88, 89, 90, 414, 91, 92, 399, 93, 94, 383, 398, 95, 96, 99, 403,
    101, 102, 103, 104, 382, 397, 105, 106, 400, 108, 401, 415, 109, 110, 111, 112,
    113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 384, 396, 387, 395,
    406, 407, 404, 405, 417, 418, 419, 420, 421, 422, 423, 424, 425, 426, 427, 428,
    429, 430, 431, 432,
]
print("found points", len(pts))
print("missing", [n for n in need if n not in pts])
for n in need:
    if n in pts:
        print(n, pts[n])

# Also check measurement aggregations
print("\n--- measurements ---")
for m in re.finditer(r"<dataCollectionMeasurement([^>]*)>(.*?)</dataCollectionMeasurement>", text, re.S):
    attrs, body = m.group(1), m.group(2)
    no = re.search(r'no="(\d+)"', attrs)
    name = re.search(r'name="([^"]*)"', attrs)
    refs = re.findall(r'dataCollectionPoint="(\d+)"', body)
    n = int(no.group(1)) if no else None
    if n in {85, 87, 89, 91, 93, 95, 99, 101, 103, 105, 107, 109, 111, 113, 115, 116, 118, 120, 122, 124, 384, 386, 775, 776, 777, 778, 779, 780, 781, 782, 783, 784} or (n and n >= 775):
        print(n, name.group(1) if name else "", "points", refs)
