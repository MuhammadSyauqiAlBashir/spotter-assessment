"""In-memory index of all truck stops, built once per process from the database (about 6,600 rows, a few ms)."""
import threading
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from scipy.spatial import cKDTree

from fuelroute.models import FuelStation

from . import geo
from .planner import Stop

_lock = threading.Lock()
_index = None


@dataclass
class StationIndex:
    rows: list[dict]
    prices: list[Decimal]
    lat: np.ndarray
    lon: np.ndarray
    tree: cKDTree

    @classmethod
    def from_db(cls) -> "StationIndex":
        rows = list(FuelStation.objects.values("opis_id", "name", "address", "city", "state", "price", "lat", "lon"))
        if not rows:
            raise RuntimeError("No truck stops loaded: run `python manage.py migrate` (it loads data/stations.csv).")
        lat = np.array([r["lat"] for r in rows])
        lon = np.array([r["lon"] for r in rows])
        return cls(rows=rows, prices=[r["price"] for r in rows], lat=lat, lon=lon,
                   tree=cKDTree(geo.to_unit_xyz(lat, lon)))

    def along_route(self, coords: np.ndarray, route_miles: np.ndarray, corridor_miles: float) -> list[Stop]:
        """Truck stops within `corridor_miles` of the route, each at the mile of its nearest route point."""
        # Cheap first cut: stops inside the route's bounding box, padded by the corridor.
        pad_lat = corridor_miles / 69.0 + 0.01
        pad_lon = pad_lat / max(0.2, float(np.cos(np.radians(np.abs(coords[:, 1]).max()))))
        mask = ((self.lat >= coords[:, 1].min() - pad_lat) & (self.lat <= coords[:, 1].max() + pad_lat)
                & (self.lon >= coords[:, 0].min() - pad_lon) & (self.lon <= coords[:, 0].max() + pad_lon))
        idx = np.nonzero(mask)[0]
        if len(idx) == 0:
            return []
        route_tree = cKDTree(geo.to_unit_xyz(coords[:, 1], coords[:, 0]))
        dist, nearest = route_tree.query(geo.to_unit_xyz(self.lat[idx], self.lon[idx]),
                                         distance_upper_bound=geo.miles_to_chord(corridor_miles))
        found = np.isfinite(dist)
        stops = [
            Stop(mile=float(route_miles[n]), price=self.prices[i], station=self.rows[i],
                 off_route_miles=float(geo.chord_to_miles(d)))
            for i, n, d in zip(idx[found], nearest[found], dist[found])
        ]
        return sorted(stops, key=lambda s: (s.mile, s.price))

    def nearest(self, lat: float, lon: float) -> Stop:
        d, i = self.tree.query(geo.to_unit_xyz([lat], [lon])[0])
        return Stop(mile=0.0, price=self.prices[i], station=self.rows[i], off_route_miles=float(geo.chord_to_miles(d)))


def get_index() -> StationIndex:
    global _index
    if _index is None:
        with _lock:
            if _index is None:
                _index = StationIndex.from_db()
    return _index


def reset_index():
    global _index
    _index = None
