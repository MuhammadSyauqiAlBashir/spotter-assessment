"""Give every truck stop in the fuel-price file a map position, offline, once.

The file only has highway-exit addresses ("I-44, EXIT 283 & US-69") plus city and state, so each stop is placed at the
centre of its city. Sources, all free to reuse:
  1. US Census Bureau 2025 Gazetteer: places (cities, towns, CDPs)       public domain
  2. US Census Bureau 2025 Gazetteer: county subdivisions (townships)    public domain
  3. GeoNames US populated places (small unincorporated communities)    CC BY 4.0, https://www.geonames.org
Writes data/stations.csv (one row per truck stop, lowest listed price) and data/us_places.csv (Census places, used to
read "City, ST" inputs without calling any API). Re-run only if the price file changes:
    python tools/build_station_coords.py [--cache DIR]
"""
import argparse
import collections
import csv
import io
import sys
import urllib.request
import zipfile
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fuelroute.names import display_name, norm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PRICES = ROOT / "data" / "fuel-prices-for-be-assessment.csv"
SOURCES = {
    "place": "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_place_national.zip",
    "cousub": "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_cousubs_national.zip",
    "geonames": "https://download.geonames.org/export/dump/US.zip",
}
def fetch(kind: str, cache: Path) -> bytes:
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / SOURCES[kind].rsplit("/", 1)[1]
    if not path.exists():
        print(f"downloading {SOURCES[kind]}", file=sys.stderr)
        with urllib.request.urlopen(SOURCES[kind], timeout=300) as r:
            path.write_bytes(r.read())
    return path.read_bytes()


def census_rows(blob: bytes):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name = next(n for n in z.namelist() if n.endswith(".txt"))
        text = z.read(name).decode("latin-1")
    for r in csv.DictReader(io.StringIO(text), delimiter="|"):
        yield r["USPS"], r["NAME"].strip(), float(r["INTPTLAT"]), float(r["INTPTLONG"].strip()), int(r["ALAND"])


def geonames_rows(blob: bytes):
    with zipfile.ZipFile(io.BytesIO(blob)) as z, z.open("US.txt") as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if p[6] != "P":  # populated places only
                continue
            for n in {p[1], p[2], *[a for a in p[3].split(",") if a.isascii()]}:
                yield p[10], n, float(p[4]), float(p[5])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=ROOT / ".cache" / "geodata")
    args = ap.parse_args()

    index: dict[tuple[str, str], tuple[float, float, str]] = {}
    places = []
    # Same name twice in a state (a city and a CDP): incorporated places first, then the larger one.
    rows = sorted(census_rows(fetch("place", args.cache)), key=lambda r: (r[1].endswith(" CDP"), -r[4]))
    for state, name, lat, lon, _ in rows:
        places.append((state, name, lat, lon))
        index.setdefault((state, norm(name)), (lat, lon, "census-place"))
    for state, name, lat, lon, _ in census_rows(fetch("cousub", args.cache)):
        index.setdefault((state, norm(name)), (lat, lon, "census-cousub"))
    for state, name, lat, lon in places:  # "Macon-Bibb County" is also "Macon"
        if "-" in name:
            index.setdefault((state, norm(name.split("-")[0])), (lat, lon, "census-place"))
    for state, name, lat, lon in geonames_rows(fetch("geonames", args.cache)):
        index.setdefault((state, norm(name)), (lat, lon, "geonames"))
    us_states = {s for s, _ in index}

    best: dict[str, dict] = {}
    for r in csv.DictReader(PRICES.open(encoding="utf-8")):
        if r["State"].strip() not in us_states:  # Canadian provinces: the route is always inside the USA
            continue
        price = Decimal(r["Retail Price"])
        sid = r["OPIS Truckstop ID"].strip()
        if sid not in best or price < best[sid]["price"]:
            best[sid] = {"opis_id": sid, "name": r["Truckstop Name"].strip(), "address": r["Address"].strip(),
                         "city": r["City"].strip(), "state": r["State"].strip(), "price": price}

    out, missing, sources = [], [], collections.Counter()
    for s in best.values():
        hit = index.get((s["state"], norm(s["city"])))
        if not hit:
            missing.append(f'{s["opis_id"]} {s["name"]}, {s["city"]}, {s["state"]}')
            continue
        sources[hit[2]] += 1
        out.append({**s, "price": str(s["price"]), "lat": f"{hit[0]:.6f}", "lon": f"{hit[1]:.6f}", "source": hit[2]})
    out.sort(key=lambda s: int(s["opis_id"]))

    with (ROOT / "data" / "stations.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["opis_id", "name", "address", "city", "state", "price", "lat", "lon", "source"])
        w.writeheader()
        w.writerows(out)
    with (ROOT / "data" / "us_places.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["state", "key", "name", "lat", "lon"])
        for state, name, lat, lon in places:  # keeps the preference order above
            w.writerow([state, norm(name), display_name(name), f"{lat:.6f}", f"{lon:.6f}"])
    print(f"US truck stops: {len(best)}, placed: {len(out)} {dict(sources)}, not placed: {len(missing)}")
    for m in missing:
        print("  not placed:", m)


if __name__ == "__main__":
    main()
