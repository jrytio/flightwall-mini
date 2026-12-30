"""Writes app/types.txt: engines and kind of every aircraft type, from the standing data of Virtual Radar Server (CC0).
   git clone --depth 1 https://github.com/vradarserver/standing-data && python -m tools.type_list standing-data"""
import csv
import glob
import os
import sys

types = {}
for path in sorted(glob.glob(os.path.join(sys.argv[1], "model-type", "schema-01", "*.csv"))):
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            code = r["ICAO"]
            if code.startswith("-") or not r["SpeciesCode"]:
                continue
            kind = (r["Engines"] or "-") + (r["EngineTypeCode"] or "-") + r["SpeciesCode"] + (r["WakeTurbulenceCode"][-1:] or "-") + ("A" if r["EnginePlacementCode"] == "A" else "")
            # rows that are in use go before those that aren't, and then what most rows say
            seen = types.setdefault(code, {})
            seen[kind] = seen.get(kind, 0) + (1000 if r["IsActive"] == "1" else 1)
groups = {}
for code, seen in types.items():
    groups.setdefault(max(sorted(seen), key=seen.get), []).append(code)
with open(os.path.join(os.path.dirname(__file__), "..", "app", "types.txt"), "w", encoding="utf-8") as f:
    f.write("# Made by tools/type_list.py from https://github.com/vradarserver/standing-data (CC0): engines, kind of engine, kind of craft, weight, A for engines at the tail\n")
    for kind in sorted(groups):
        f.write(" ".join([kind, *sorted(groups[kind])]) + "\n")
print(len(types), "types,", len(groups), "kinds")
