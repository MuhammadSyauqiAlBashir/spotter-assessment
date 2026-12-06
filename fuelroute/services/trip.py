"""Put it together: locations -> one route call -> truck stops along it -> cheapest fuel plan -> JSON-ready dict."""
import hashlib
import time
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache

from . import geo
from .places import Location
from .planner import NoFuelInRange, Stop, plan_fuel
from .routing import get_route
from .stations import get_index

PLAN_VERSION = "v1"


def plan_key(start: Location, finish: Location) -> str:
    raw = f"{PLAN_VERSION}:{start.lat:.4f},{start.lon:.4f};{finish.lat:.4f},{finish.lon:.4f}"
    return "plan:" + hashlib.sha1(raw.encode()).hexdigest()


def _station(stop: Stop) -> dict:
    s = stop.station
    return {"opis_id": s["opis_id"], "name": s["name"], "address": s["address"], "city": s["city"],
            "state": s["state"], "lat": round(s["lat"], 6), "lon": round(s["lon"], 6)}


def plan_trip(start: Location, finish: Location) -> dict:
    """Full result for a trip. Cached, so a repeated trip costs no routing call and returns in milliseconds."""
    t0 = time.perf_counter()
    key = plan_key(start, finish)
    hit = cache.get(key)
    if hit:
        hit = {**hit, "meta": {**hit["meta"], "cached": True, "routing_api_calls": 0,
                               "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)}}
        return hit

    cfg = settings.FUEL_PLANNER
    mpg, max_range = cfg["MILES_PER_GALLON"], cfg["MAX_RANGE_MILES"]
    capacity = max_range / mpg

    route, calls = get_route((start.lat, start.lon), (finish.lat, finish.lon))
    dense = geo.densify(route.coords)
    along = geo.cumulative_miles(dense)
    # Use the road distance the routing API reports; scale the measured geometry to it.
    if along[-1] > 0:
        along = along * (route.distance_miles / along[-1])
    total = route.distance_miles

    index = get_index()
    plan = corridor = stops = None
    for corridor in cfg["CORRIDORS_MILES"]:
        stops = index.along_route(dense, along, corridor)
        near_start = [s for s in stops if s.mile <= cfg["START_RADIUS_MILES"]]
        start_stop = (min(near_start, key=lambda s: (s.price, s.mile)) if near_start
                      else index.nearest(start.lat, start.lon))
        start_stop = Stop(mile=0.0, price=start_stop.price, station=start_stop.station,
                          off_route_miles=start_stop.off_route_miles + start_stop.mile)
        try:
            plan = plan_fuel(stops, total, start_stop, capacity, mpg)
            break
        except NoFuelInRange:
            continue
    if plan is None:
        raise NoFuelInRange(0, max_range)

    start_fill, *refuels = plan.purchases
    result = {
        "start": start.as_dict(),
        "finish": finish.as_dict(),
        "vehicle": {"max_range_miles": max_range, "miles_per_gallon": mpg, "tank_gallons": capacity},
        "route": {
            "distance_miles": round(total, 1),
            "duration_hours": round(route.duration_hours, 2),
            "provider": route.provider,
            "geometry": {"type": "LineString", "coordinates": geo.simplify_for_output(route.coords)},
        },
        "start_fill": {
            "note": "Trip starts with a full tank, priced at the cheapest truck stop near the start.",
            "station": _station(start_fill.stop),
            "price_per_gallon": str(start_fill.stop.price.quantize(Decimal("0.001"))),
            "gallons": round(start_fill.gallons, 2),
            "cost": str(start_fill.cost),
            "distance_from_start_miles": round(start_fill.stop.off_route_miles, 1),
        },
        "fuel_stops": [
            {
                "stop_number": n,
                "route_mile": round(p.stop.mile, 1),
                "station": _station(p.stop),
                "price_per_gallon": str(p.stop.price.quantize(Decimal("0.001"))),
                "gallons": round(p.gallons, 2),
                "cost": str(p.cost),
                "fuel_on_arrival_gallons": round(p.fuel_on_arrival, 2),
                "off_route_miles": round(p.stop.off_route_miles, 1),
            }
            for n, p in enumerate(refuels, start=1)
        ],
        "summary": {
            "total_fuel_cost": str(plan.trip_fuel_cost),
            "fuel_used_gallons": round(plan.fuel_used_gallons, 2),
            "number_of_fuel_stops": len(refuels),
            "money_spent_at_pump": str(plan.money_spent_at_pump),
            "fuel_left_on_arrival_gallons": round(plan.fuel_left_gallons, 2),
            "fuel_left_on_arrival_value": str(plan.fuel_left_value),
            "currency": "USD",
            "explanation": "total_fuel_cost = the gallons burned on this trip (distance / mpg), each priced where it "
                           "was bought. Fuel still in the tank at arrival is listed separately.",
        },
        "meta": {
            "cached": False,
            "routing_api_calls": calls,
            "truck_stops_on_route": len(stops),
            "corridor_miles": corridor,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        },
    }
    cache.set(key, result)
    return result
