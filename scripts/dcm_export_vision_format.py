"""Export Opt4a DCM demand (served+latent) as $VISION DATACOLLECTIONMEASUREMENT tables."""
from __future__ import annotations

import csv
from pathlib import Path

WIDE = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)\DCM_hourly_Opt4a_wide.csv")
OUT_DIR = Path(r"C:\Users\ArashFatemi\Downloads\New folder (87)")

META = {
    85: ("EB - WF Coburns  - Lane 1,EB - WF Coburns  - Lane 2", "85,86"),
    87: ("EB - Coburns Ferris  - Lane 1,EB - Coburns Ferris - Lane 2", "87,88"),
    89: ("EB - Ferris Leakes - Lane 1,EB - Ferris Leakes - Lane 2", "89,90,414"),
    91: ("EB - Leakes Hopkin - Lane 1,EB - Leakes Hopkin - Lane 2", "91,92,399"),
    93: (
        "EB - Hopkin Ballarat - Lane 1,EB - Hopkin Ballarat - Lane 2,EB - Hopkin Ballarat - Lane 3",
        "93,94,383,398",
    ),
    95: ("EB - Ballarat Chisholm - Lane 1,EB - Ballarat Chisholm - Lane 2", "95,96"),
    99: ("EB - WF M80 - Lane 1,EB - WF M80 - Lane 2", "99,403"),
    101: ("WB - WF M80 - Lane 1,WB - WF M80 - Lane 2", "101,102"),
    103: (
        "WB - Ballarat Hopkins - Lane 1,WB - Ballarat Hopkins - Lane 2,WB - Ballarat Hopkins - Lane 3",
        "103,104,382,397",
    ),
    105: ("WB - Hopkins Leakes - Lane 1,WB - Hopkins Leakes - Lane 2", "105,106,400"),
    107: ("WB - Leakes Ferris - Lane 1,WB - Leakes Ferris - Lane 2", "108,401,415"),
    109: ("WB - Ferris Coburns - Lane 1,WB - Ferris Coburns - Lane 2", "109,110"),
    111: ("WB - WF Coburns - Lane 1,WB - WF Coburns - Lane 2", "111,112"),
    113: ("WB - WF Chisholm - Lane 1,WB - WF Chisholm - Lane 2", "113,114"),
    115: ("NB - Christie Ballarat - Lane 1", "115"),
    116: ("NB -WF Ramp Ballarat - Lane 1,NB -WF Ramp Ballarat - Lane 2", "116,117"),
    118: (
        "NB - Ballarat Caroline Spring  - Lane 1,NB - Ballarat Caroline Spring  - Lane 2",
        "118,119",
    ),
    120: (
        "SB - Ballarat Caroline Spring  - Lane 1,SB - Ballarat Caroline Spring  - Lane 2",
        "120,121",
    ),
    122: ("SB -WF Ramp Ballarat - Lane 1,SB -WF Ramp Ballarat - Lane 2", "122,123"),
    124: ("SB - Christie Ballarat - Lane 1", "124"),
    384: ("EB - Christies Ballarat - Lane 1,EB - Christies Ballarat - Lane 2", "384,396"),
    386: ("WB - Christies Ballarat - Lane 1,WB - Christies Ballarat - Lane 2", "387,395"),
    775: ("WB - Robinsons M80", "406,407"),
    776: ("EB - Robinsons M80", "404,405"),
    777: ("Christies Start Ramp", "417,418"),
    778: ("Christies End Ramp", "419,420"),
    779: ("Christies Before Merge", "421,422"),
    780: ("Christies After Merge", "423,424"),
    781: ("Robinsons Start Ramp", "425,426"),
    782: ("Robinsons End Ramp", "427,428"),
    783: ("Robinsons Before Merge", "429,430"),
    784: ("Robinsons After Merge", "431,432"),
}

AM_HRS = ["AM_4am-5am", "AM_5am-6am", "AM_6am-7am", "AM_7am-8am"]
PM_HRS = ["PM_2pm-3pm", "PM_3pm-4pm", "PM_4pm-5pm", "PM_5pm-6pm", "PM_6pm-7pm"]


def write_vision(path: Path, hour_cols: list[str], rows: list[dict]) -> None:
    n = len(hour_cols)
    header = [
        "$DATACOLLECTIONMEASUREMENT:NO",
        "NAME",
        "DATACOLLECTIONPOINTS",
        "VEHS(CURRENT,TOTAL,ALL)",
    ] + [f"VEHS(CURRENT,{i},ALL)" for i in range(1, n + 1)]
    lines = ["$VISION", "\t".join(header)]
    for r in rows:
        no = int(r["dcm_no"])
        name, pts = META[no]
        vals = [float(r[c] or 0) for c in hour_cols]
        total = sum(vals)
        cells = [str(no), name, pts, str(int(round(total)))] + [
            str(int(round(v))) for v in vals
        ]
        lines.append("\t".join(cells))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {path}")


def main() -> None:
    rows = list(csv.DictReader(WIDE.open(encoding="utf-8")))
    write_vision(OUT_DIR / "DCM_AM_Opt4a_demand.txt", AM_HRS, rows)
    write_vision(OUT_DIR / "DCM_PM_Opt4a_demand.txt", PM_HRS, rows)


if __name__ == "__main__":
    main()
