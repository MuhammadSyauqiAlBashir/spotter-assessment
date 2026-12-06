"""Distances on the Earth's surface, done with numpy so whole routes are measured at once."""
import numpy as np

EARTH_RADIUS_MILES = 3958.7613


def to_unit_xyz(lat, lon) -> np.ndarray:
    """Latitude/longitude (degrees) -> points on the unit sphere, so a KD-tree can search them."""
    la, lo = np.radians(np.asarray(lat, dtype=float)), np.radians(np.asarray(lon, dtype=float))
    return np.column_stack((np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)))


def chord_to_miles(chord) -> np.ndarray:
    """Straight-line distance between two unit-sphere points -> great-circle miles."""
    return 2 * np.arcsin(np.clip(np.asarray(chord) / 2, 0, 1)) * EARTH_RADIUS_MILES


def miles_to_chord(miles: float) -> float:
    return float(2 * np.sin(miles / EARTH_RADIUS_MILES / 2))


def haversine_miles(lat1, lon1, lat2, lon2) -> np.ndarray:
    la1, lo1, la2, lo2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def densify(coords: np.ndarray, max_step_miles: float = 0.5) -> np.ndarray:
    """Insert points so no two neighbours on the line are more than `max_step_miles` apart.

    `coords` is an (n, 2) array of [lon, lat]. Long straight highway segments can be miles between vertices;
    densifying keeps "nearest point on the route" accurate to about a quarter of a mile.
    """
    if len(coords) < 2:
        return coords
    lon, lat = coords[:, 0], coords[:, 1]
    seg = haversine_miles(lat[:-1], lon[:-1], lat[1:], lon[1:])
    parts = np.maximum(1, np.ceil(seg / max_step_miles).astype(int))
    seg_index = np.repeat(np.arange(len(parts)), parts)
    step = np.arange(len(seg_index)) - np.repeat(np.cumsum(parts) - parts, parts) + 1
    t = (step / parts[seg_index])[:, None]
    points = coords[seg_index] + (coords[seg_index + 1] - coords[seg_index]) * t
    return np.vstack((coords[:1], points))


def cumulative_miles(coords: np.ndarray) -> np.ndarray:
    """Distance from the start to every point of an (n, 2) [lon, lat] line."""
    if len(coords) == 0:
        return np.zeros(0)
    seg = haversine_miles(coords[:-1, 1], coords[:-1, 0], coords[1:, 1], coords[1:, 0])
    return np.concatenate(([0.0], np.cumsum(seg)))


def simplify_for_output(coords: np.ndarray, min_step_miles: float = 0.5) -> list[list[float]]:
    """Thin a dense route for the JSON response: keep a point every `min_step_miles` (plus the last one)."""
    if len(coords) <= 2:
        return np.round(coords, 5).tolist()
    miles = cumulative_miles(coords)
    _, keep = np.unique(np.floor(miles / min_step_miles), return_index=True)
    keep = np.append(keep, len(coords) - 1) if keep[-1] != len(coords) - 1 else keep
    return np.round(coords[keep], 5).tolist()
