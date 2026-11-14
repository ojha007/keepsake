#!/usr/bin/env python3
"""Build api/app/data/places.tsv.gz and countries.tsv: the offline place-name lookup (indexing/placenames.py).

    python api/tools/build_placenames.py cities1000.txt admin1CodesASCII.txt countryInfo.txt
        GeoNames' own files (https://download.geonames.org/export/dump/): the freshest data
    python api/tools/build_placenames.py rg_cities1000.csv iso3166-1.json
        the copy inside the reverse_geocoder package (GeoNames 2015) and pycountry's country list

Place data (c) GeoNames, CC BY 4.0 (https://www.geonames.org). Every place with 1,000+ people: about 140,000.
"""
from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "data"
SHORT = {"US": "United States", "GB": "United Kingdom", "KR": "South Korea", "KP": "North Korea", "RU": "Russia",
         "IR": "Iran", "VN": "Vietnam", "LA": "Laos", "SY": "Syria", "TW": "Taiwan", "BO": "Bolivia", "VE": "Venezuela",
         "TZ": "Tanzania", "MD": "Moldova", "CZ": "Czechia", "BN": "Brunei", "FM": "Micronesia", "PS": "Palestine"}


def from_geonames(cities: str, admin1: str, countries: str):
    regions = {}
    for line in Path(admin1).read_text(encoding="utf-8").splitlines():
        code, name, *_ = line.split("\t")
        regions[code] = name
    names = {}
    for line in Path(countries).read_text(encoding="utf-8").splitlines():
        if not line.startswith("#") and line.strip():
            f = line.split("\t")
            names[f[0]] = f[4]
    rows = []
    for line in Path(cities).read_text(encoding="utf-8").splitlines():
        f = line.split("\t")
        rows.append((float(f[4]), float(f[5]), f[1], regions.get(f"{f[8]}.{f[10]}", ""), f[8]))
    return rows, names


def from_package(rg_csv: str, iso_json: str):
    with open(rg_csv, encoding="utf-8") as f:
        rows = [(float(r["lat"]), float(r["lon"]), r["name"], r["admin1"], r["cc"]) for r in csv.DictReader(f)]
    countries = json.loads(Path(iso_json).read_text(encoding="utf-8"))["3166-1"]
    names = {c["alpha_2"]: c.get("common_name") or c["name"] for c in countries}
    return rows, names


def main(args: list[str]) -> int:
    if len(args) == 3:
        rows, names = from_geonames(*args)
    elif len(args) == 2:
        rows, names = from_package(*args)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    names.update(SHORT)
    OUT.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda r: (r[4], r[2]))
    with gzip.open(OUT / "places.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        for lat, lon, name, region, cc in rows:
            f.write(f"{lat:.3f}\t{lon:.3f}\t{name}\t{region}\t{cc}\n")
    with open(OUT / "countries.tsv", "w", encoding="utf-8") as f:
        for cc in sorted(names):
            f.write(f"{cc}\t{names[cc]}\n")
    print(f"{len(rows):,} places, {len(names)} countries -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
