import json
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from fuelroute.services import stations

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "ors_ny_la.json").read_text())
LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "tests"}}


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data, self.status_code, self.text = data, status_code, json.dumps(data)

    def json(self):
        return self._data


@override_settings(CACHES=LOCMEM, ORS_API_KEY="test-key",
                   REST_FRAMEWORK={"DEFAULT_AUTHENTICATION_CLASSES": [], "UNAUTHENTICATED_USER": None,
                                   "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"]})
class RouteApiTests(TestCase):
    """Uses the truck stops loaded by the data migration and a recorded OpenRouteService route (no network)."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        stations.reset_index()
        patcher = mock.patch("fuelroute.services.routing.requests.request", return_value=FakeResponse(FIXTURE))
        self.http = patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, **params):
        return self.client.get(reverse("route-plan"), params)

    def test_new_york_to_los_angeles(self):
        r = self.get(start="New York, NY", finish="Los Angeles, CA")
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(self.http.call_count, 1)                 # exactly one routing call
        self.assertEqual(body["meta"]["map_api_calls_total"], 1)
        self.assertGreater(body["route"]["distance_miles"], 2700)
        self.assertEqual(body["route"]["geometry"]["type"], "LineString")
        self.assertGreaterEqual(body["summary"]["number_of_fuel_stops"], 5)  # 2,800 miles at 500 per tank
        # Stops are in route order and never more than a tank apart.
        miles = [0] + [s["route_mile"] for s in body["fuel_stops"]] + [body["route"]["distance_miles"]]
        self.assertEqual(miles, sorted(miles))
        self.assertLessEqual(max(b - a for a, b in zip(miles, miles[1:])), 500 + 1)
        # Total cost = gallons burned, priced where bought; gallons = miles / 10.
        self.assertAlmostEqual(body["summary"]["fuel_used_gallons"], body["route"]["distance_miles"] / 10, delta=0.1)
        spent = Decimal(body["start_fill"]["cost"]) + sum(Decimal(s["cost"]) for s in body["fuel_stops"])
        self.assertAlmostEqual(float(spent - Decimal(body["summary"]["fuel_left_on_arrival_value"])),
                               float(body["summary"]["total_fuel_cost"]), delta=0.05)
        self.assertIn("/map/?start=New+York", body["map_url"])

    def test_repeat_request_is_served_from_cache_without_api_calls(self):
        self.get(start="New York, NY", finish="Los Angeles, CA")
        r = self.get(start="New York, NY", finish="Los Angeles, CA").json()
        self.assertEqual(self.http.call_count, 1)
        self.assertTrue(r["meta"]["cached"])
        self.assertEqual(r["meta"]["map_api_calls_total"], 0)

    def test_post_json_works_too(self):
        r = self.client.post(reverse("route-plan"), {"start": "New York, NY", "finish": "Los Angeles, CA"},
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)

    def test_falls_back_to_osrm_when_openrouteservice_fails(self):
        osrm = {"code": "Ok", "routes": [{"distance": FIXTURE["features"][0]["properties"]["summary"]["distance"],
                                          "duration": 150000, "geometry": FIXTURE["features"][0]["geometry"]}]}
        self.http.side_effect = [FakeResponse({"error": "quota"}, 403), FakeResponse(osrm)]
        r = self.get(start="New York, NY", finish="Los Angeles, CA").json()
        self.assertEqual(r["route"]["provider"], "osrm (driving)")
        self.assertEqual(r["meta"]["routing_api_calls"], 2)

    def test_map_and_geojson_reuse_the_cached_plan(self):
        self.get(start="New York, NY", finish="Los Angeles, CA")
        page = self.client.get(reverse("route-map"), {"start": "New York, NY", "finish": "Los Angeles, CA"})
        self.assertContains(page, "leaflet")
        self.assertContains(page, "total fuel cost")
        gj = self.client.get(reverse("route-geojson"), {"start": "New York, NY", "finish": "Los Angeles, CA"})
        kinds = [f["properties"]["kind"] for f in gj.json()["features"]]
        self.assertEqual(kinds[:3], ["route", "start", "finish"])
        self.assertIn("fuel_stop", kinds)
        self.assertEqual(self.http.call_count, 1)

    def test_missing_or_bad_input(self):
        self.assertEqual(self.get(start="New York, NY").status_code, 400)
        r = self.get(start="51.5,-0.12", finish="Los Angeles, CA")
        self.assertEqual((r.status_code, r.json()["field"]), (400, "start"))
        self.assertEqual(self.http.call_count, 0)

    def test_routing_failure_is_a_clear_502(self):
        self.http.side_effect = [FakeResponse({"error": "down"}, 503), FakeResponse({"code": "NoRoute"}, 400)]
        r = self.get(start="New York, NY", finish="Los Angeles, CA")
        self.assertEqual(r.status_code, 502)
        self.assertIn("Routing service", r.json()["error"])
