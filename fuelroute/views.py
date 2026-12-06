import time
from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import TripRequestSerializer
from .services.places import LocationError, resolve
from .services.planner import NoFuelInRange
from .services.routing import RoutingError
from .services.trip import plan_trip


class TripError(Exception):
    def __init__(self, status_code: int, message: str, field: str | None = None):
        super().__init__(message)
        self.status_code, self.message, self.field = status_code, message, field


def build_plan(start_text: str, finish_text: str) -> dict:
    t0 = time.perf_counter()
    geocode_calls = 0
    resolved = {}
    for field, text in (("start", start_text), ("finish", finish_text)):
        try:
            resolved[field], calls = resolve(text)
        except LocationError as e:
            raise TripError(status.HTTP_400_BAD_REQUEST, f"{field}: {e}", field) from e
        geocode_calls += calls
    try:
        result = plan_trip(resolved["start"], resolved["finish"])
    except RoutingError as e:
        raise TripError(status.HTTP_502_BAD_GATEWAY, f"Routing service could not build the route: {e}") from e
    except NoFuelInRange as e:
        raise TripError(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    meta = result["meta"]
    meta["geocoding_api_calls"] = geocode_calls
    meta["map_api_calls_total"] = geocode_calls + meta["routing_api_calls"]
    meta["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return result


class RoutePlanView(APIView):
    """GET /api/v1/route/?start=Dallas, TX&finish=Chicago, IL   (or POST the same fields as JSON)."""

    def get(self, request):
        return self._handle(request, request.query_params)

    def post(self, request):
        return self._handle(request, request.data)

    def _handle(self, request, data):
        s = TripRequestSerializer(data=data)
        if not s.is_valid():
            return Response({"error": "Both 'start' and 'finish' are required.", "fields": s.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            result = build_plan(s.validated_data["start"], s.validated_data["finish"])
        except TripError as e:
            body = {"error": e.message} | ({"field": e.field} if e.field else {})
            return Response(body, status=e.status_code)
        query = urlencode({"start": s.validated_data["start"], "finish": s.validated_data["finish"]})
        result["map_url"] = request.build_absolute_uri(f"{reverse('route-map')}?{query}")
        result["geojson_url"] = request.build_absolute_uri(f"{reverse('route-geojson')}?{query}")
        return Response(result)


class RouteGeoJSONView(APIView):
    """The same trip as a GeoJSON FeatureCollection (route line + fuel stops), e.g. for geojson.io."""

    def get(self, request):
        s = TripRequestSerializer(data=request.query_params)
        if not s.is_valid():
            return Response({"error": "Both 'start' and 'finish' are required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            r = build_plan(s.validated_data["start"], s.validated_data["finish"])
        except TripError as e:
            return Response({"error": e.message}, status=e.status_code)
        return Response(to_geojson(r), content_type="application/geo+json")


def to_geojson(r: dict) -> dict:
    def point(lat, lon, props):
        return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props}

    features = [{"type": "Feature", "geometry": r["route"]["geometry"],
                 "properties": {"kind": "route", **{k: v for k, v in r["route"].items() if k != "geometry"}}}]
    features.append(point(r["start"]["lat"], r["start"]["lon"], {"kind": "start", "name": r["start"]["name"]}))
    features.append(point(r["finish"]["lat"], r["finish"]["lon"], {"kind": "finish", "name": r["finish"]["name"]}))
    sf = r["start_fill"]
    features.append(point(sf["station"]["lat"], sf["station"]["lon"],
                          {"kind": "start_fill", **sf["station"], "price_per_gallon": sf["price_per_gallon"],
                           "gallons": sf["gallons"], "cost": sf["cost"]}))
    for f in r["fuel_stops"]:
        features.append(point(f["station"]["lat"], f["station"]["lon"],
                              {"kind": "fuel_stop", "stop_number": f["stop_number"], **f["station"],
                               "route_mile": f["route_mile"], "price_per_gallon": f["price_per_gallon"],
                               "gallons": f["gallons"], "cost": f["cost"]}))
    return {"type": "FeatureCollection", "features": features, "properties": r["summary"]}


def route_map(request):
    """HTML map of a trip (Leaflet + OpenStreetMap tiles), drawn from the cached plan: no extra routing call."""
    start, finish = request.GET.get("start", ""), request.GET.get("finish", "")
    ctx = {"start": start, "finish": finish, "plan": None, "error": None}
    if start and finish:
        try:
            ctx["plan"] = build_plan(start, finish)
        except TripError as e:
            ctx["error"] = e.message
    return render(request, "fuelroute/map.html", ctx)
