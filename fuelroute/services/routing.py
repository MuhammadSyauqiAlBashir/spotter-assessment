"""One call to a free routing API per new trip: OpenRouteService (HeiGIT) if a key is set, else public OSRM.

Results are cached by the rounded start/finish coordinates, so asking for the same trip again makes no call.
"""
import hashlib
import logging
from dataclasses import dataclass

import numpy as np
import requests
from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)
METERS_PER_MILE = 1609.344


class RoutingError(Exception):
    """The routing API couldn't give a route (no road connection, service down, bad key...)."""


@dataclass
class Route:
    coords: np.ndarray         # (n, 2) [lon, lat] along the road
    distance_miles: float
    duration_hours: float
    provider: str


def _cache_key(start: tuple[float, float], finish: tuple[float, float]) -> str:
    raw = f"{start[0]:.4f},{start[1]:.4f};{finish[0]:.4f},{finish[1]:.4f}"
    return "route:v1:" + hashlib.sha1(raw.encode()).hexdigest()


def get_route(start: tuple[float, float], finish: tuple[float, float]) -> tuple[Route, int]:
    """Route between two (lat, lon) points. Returns the route and how many routing-API calls were made (0 or 1;
    2 only if OpenRouteService failed and OSRM was tried as the backup)."""
    key = _cache_key(start, finish)
    hit = cache.get(key)
    if hit:
        return Route(np.asarray(hit["coords"]), hit["distance_miles"], hit["duration_hours"], hit["provider"]), 0

    calls, errors = 0, []
    providers = ([("openrouteservice", _ors)] if settings.ORS_API_KEY else []) + [("osrm", _osrm)]
    for name, fn in providers:
        calls += 1
        try:
            route = fn(start, finish)
        except RoutingError as e:
            log.warning("routing via %s failed: %s", name, e)
            errors.append(f"{name}: {e}")
            continue
        cache.set(key, {"coords": route.coords.tolist(), "distance_miles": route.distance_miles,
                        "duration_hours": route.duration_hours, "provider": route.provider})
        return route, calls
    raise RoutingError("; ".join(errors))


def _post_or_get(method: str, url: str, **kw) -> dict:
    try:
        r = requests.request(method, url, timeout=settings.ROUTING_TIMEOUT_S, **kw)
    except requests.RequestException as e:
        raise RoutingError(f"network error ({type(e).__name__})") from e
    if r.status_code != 200:
        try:
            detail = r.json().get("error", r.text[:200])
            if isinstance(detail, dict):
                detail = detail.get("message", detail)
        except ValueError:
            detail = r.text[:200]
        raise RoutingError(f"HTTP {r.status_code}: {detail}")
    return r.json()


def _ors(start, finish) -> Route:
    url = f"{settings.ORS_BASE_URL}/openrouteservice/v2/directions/{settings.ORS_PROFILE}/geojson"
    data = _post_or_get("POST", url, headers={"Authorization": settings.ORS_API_KEY},
                        json={"coordinates": [[start[1], start[0]], [finish[1], finish[0]]], "instructions": False,
                              "units": "m"})
    try:
        feature = data["features"][0]
        summary = feature["properties"]["summary"]
        coords = np.asarray(feature["geometry"]["coordinates"], dtype=float)[:, :2]
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise RoutingError("unexpected response from OpenRouteService") from e
    return Route(coords, summary["distance"] / METERS_PER_MILE, summary.get("duration", 0) / 3600,
                 f"openrouteservice ({settings.ORS_PROFILE})")


def _osrm(start, finish) -> Route:
    url = (f"{settings.OSRM_BASE_URL}/route/v1/driving/{start[1]:.6f},{start[0]:.6f};{finish[1]:.6f},{finish[0]:.6f}")
    data = _post_or_get("GET", url, params={"overview": "full", "geometries": "geojson", "steps": "false"})
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError(f"OSRM: {data.get('message') or data.get('code')}")
    route = data["routes"][0]
    return Route(np.asarray(route["geometry"]["coordinates"], dtype=float), route["distance"] / METERS_PER_MILE,
                 route["duration"] / 3600, "osrm (driving)")
