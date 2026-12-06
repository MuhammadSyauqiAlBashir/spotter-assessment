import numpy as np
from django.test import SimpleTestCase, override_settings

from fuelroute.services import geo
from fuelroute.services.places import LocationError, resolve


class GeoTests(SimpleTestCase):
    def test_densify_keeps_ends_and_spacing(self):
        line = np.array([[-96.8, 32.78], [-95.37, 29.76]])
        dense = geo.densify(line, 0.5)
        self.assertTrue(np.allclose(dense[0], line[0]) and np.allclose(dense[-1], line[-1]))
        steps = np.diff(geo.cumulative_miles(dense))
        self.assertLessEqual(steps.max(), 0.505)  # straight lon/lat steps, not exact great-circle
        self.assertAlmostEqual(geo.cumulative_miles(dense)[-1], geo.cumulative_miles(line)[-1], delta=0.5)

    def test_dallas_to_houston_straight_line(self):
        self.assertAlmostEqual(float(geo.haversine_miles(32.7767, -96.797, 29.7604, -95.3698)), 224.5, delta=1.5)


@override_settings(ORS_API_KEY="")
class PlacesTests(SimpleTestCase):
    def test_coordinates(self):
        loc, calls = resolve("40.7128, -74.0060")
        self.assertEqual((round(loc.lat, 4), round(loc.lon, 4), loc.resolved_by, calls),
                         (40.7128, -74.006, "coordinates", 0))

    def test_city_and_state_in_any_common_form(self):
        for text in ("St. Louis, MO", "saint louis, missouri", "Saint Louis , mo"):
            loc, calls = resolve(text)
            self.assertEqual((loc.name, calls), ("St. Louis, MO", 0), text)

    def test_outside_usa_is_rejected(self):
        with self.assertRaises(LocationError):
            resolve("51.5072,-0.1276")  # London

    def test_unknown_place_without_geocoder_key(self):
        with self.assertRaisesMessage(LocationError, "not found"):
            resolve("Atlantis, ZZ")
