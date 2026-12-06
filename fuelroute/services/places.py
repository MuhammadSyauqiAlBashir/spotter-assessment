"""Turn the user's start/finish text into a point inside the USA.

Accepted: "lat,lon" (e.g. "40.7128,-74.0060"), or "City, ST" / "City, State" (e.g. "Dallas, TX", "Reno, Nevada").
Cities are looked up offline in the US Census places list (data/us_places.csv), so the common case costs no API call.
Anything else (a street address, a city without a state) is sent to OpenRouteService's geocoder, only if a key is set;
a result outside the USA is refused.
"""
import csv
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import requests
from django.conf import settings

from fuelroute.names import STATES, norm, state_code

PLACES_CSV = Path(settings.BASE_DIR) / "data" / "us_places.csv"
COORDS = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
# Rough boxes: lower 48, Alaska, Hawaii.
US_BOXES = [(24.3, 49.5, -125.0, -66.8), (51.0, 71.6, -180.0, -129.0), (18.8, 22.4, -160.6, -154.7)]

_lock = threading.Lock()
_places: dict[tuple[str, str], tuple[str, float, float]] | None = None


class LocationError(ValueError):
    pass


@dataclass
class Location:
    query: str
    name: str
    lat: float
    lon: float
    resolved_by: str      # "coordinates" | "us-census-places" | "openrouteservice-geocoder"

    def as_dict(self) -> dict:
        return {"query": self.query, "name": self.name, "lat": round(self.lat, 6), "lon": round(self.lon, 6),
                "resolved_by": self.resolved_by}


def in_usa(lat: float, lon: float) -> bool:
    return any(a <= lat <= b and c <= lon <= d for a, b, c, d in US_BOXES)


def _load_places() -> dict:
    global _places
    if _places is None:
        with _lock:
            if _places is None:
                table = {}
                with PLACES_CSV.open(encoding="utf-8") as f:
                    for r in csv.DictReader(f):
                        table.setdefault((r["state"], r["key"]), (r["name"], float(r["lat"]), float(r["lon"])))
                _places = table
    return _places


def resolve(text: str) -> tuple[Location, int]:
    """Returns the location and the number of map-API calls made for it (0 unless the geocoder was needed)."""
    query = (text or "").strip()
    if not query:
        raise LocationError("is empty")
    m = COORDS.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not in_usa(lat, lon):
            raise LocationError(f"{lat},{lon} is not inside the USA (expected 'lat,lon')")
        return Location(query, f"{lat:.5f},{lon:.5f}", lat, lon, "coordinates"), 0

    if "," in query:
        city, _, state = query.rpartition(",")
        code = state_code(state)
        if code:
            hit = _load_places().get((code, norm(city)))
            if hit:
                return Location(query, f"{hit[0]}, {code}", hit[1], hit[2], "us-census-places"), 0

    if settings.ORS_API_KEY:
        return _geocode(query), 1
    raise LocationError(f"'{query}' was not found. Use 'City, ST' (e.g. 'Dallas, TX') or 'lat,lon'.")


def _geocode(query: str) -> Location:
    try:
        r = requests.get(f"{settings.ORS_BASE_URL}/pelias/v1/search", timeout=settings.ROUTING_TIMEOUT_S,
                         headers={"Authorization": settings.ORS_API_KEY},
                         params={"text": query, "size": 1})  # worldwide, so "Paris, France" is refused below
        r.raise_for_status()
        features = r.json().get("features") or []
    except (requests.RequestException, ValueError) as e:
        raise LocationError(f"'{query}' could not be looked up (geocoder unavailable)") from e
    if not features:
        raise LocationError(f"'{query}' was not found in the USA")
    lon, lat = features[0]["geometry"]["coordinates"][:2]
    if not in_usa(lat, lon):
        raise LocationError(f"'{query}' is not inside the USA")
    label = features[0].get("properties", {}).get("label") or query
    return Location(query, label, float(lat), float(lon), "openrouteservice-geocoder")


__all__ = ["Location", "LocationError", "resolve", "in_usa", "STATES"]
