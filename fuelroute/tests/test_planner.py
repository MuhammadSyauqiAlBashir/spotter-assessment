import itertools
import random
from decimal import Decimal

from django.test import SimpleTestCase

from fuelroute.services.planner import NoFuelInRange, Stop, plan_fuel


def stop(mile, price, name=None):
    return Stop(mile=mile, price=Decimal(str(price)), station={"name": name or f"S{mile}"})


def brute_force_min_spend(stops, total, start_price, cap=50, mpg=10):
    """Exact optimum by dynamic programming over whole gallons (positions are multiples of 10 miles)."""
    points = [(0, Decimal(str(start_price)))] + [(s.mile, s.price) for s in stops if 0 < s.mile < total]
    points.append((total, None))
    best = {cap: Decimal(cap) * Decimal(str(start_price))}  # fuel level -> money spent so far (start: full tank)
    for (m0, price), (m1, _) in itertools.pairwise(points):
        need = int(round((m1 - m0) / mpg))
        nxt = {}
        for fuel, spent in best.items():
            for buy in range(0, cap - fuel + 1):
                if m0 == 0 and buy:  # the start tank is already full
                    break
                left = fuel + buy - need
                if left < 0:
                    continue
                cost = spent + (price * buy if price is not None else 0)
                if left not in nxt or cost < nxt[left]:
                    nxt[left] = cost
        best = nxt
    return min(best.values()) if best else None


class PlannerTests(SimpleTestCase):
    def test_short_trip_needs_no_stop(self):
        plan = plan_fuel([stop(100, 2.5)], 300, stop(0, 3.0))
        self.assertEqual(len(plan.purchases), 1)  # only the start fill
        self.assertAlmostEqual(plan.fuel_used_gallons, 30)
        self.assertEqual(plan.trip_fuel_cost, Decimal("90.00"))  # 30 gal burned, all from the $3.00 start tank
        self.assertAlmostEqual(plan.fuel_left_gallons, 20)

    def test_buys_only_enough_to_reach_a_cheaper_stop(self):
        stops = [stop(450, 3.5), stop(700, 2.0), stop(950, 4.0)]
        plan = plan_fuel(stops, 1000, stop(0, 3.0))
        bought = {p.stop.mile: round(p.gallons, 6) for p in plan.purchases[1:]}
        # From the start, $3.50 at mile 450 isn't cheaper, so drive on full; at 450 buy just enough for mile 700,
        # then fill enough at $2.00 to finish.
        self.assertEqual(bought, {450: 20.0, 700: 30.0})
        self.assertEqual(plan.trip_fuel_cost, Decimal("50") * 3 + Decimal("20") * Decimal("3.5") + 30 * 2)

    def test_fills_up_when_nothing_ahead_is_cheaper(self):
        stops = [stop(400, 2.0), stop(800, 3.0), stop(1100, 3.5)]
        plan = plan_fuel(stops, 1200, stop(0, 3.0))
        first = plan.purchases[1]
        self.assertEqual(first.stop.mile, 400)
        self.assertAlmostEqual(first.gallons, 40)  # arrive with 10, fill to 50 at the cheapest price around

    def test_gap_longer_than_one_tank_raises(self):
        with self.assertRaises(NoFuelInRange):
            plan_fuel([stop(300, 3.0), stop(900, 3.0)], 1200, stop(0, 3.0))

    def test_every_gallon_burned_is_paid_for(self):
        stops = [stop(m, 3 + (m % 7) / 10) for m in range(120, 2900, 130)]
        plan = plan_fuel(stops, 2900, stop(0, 3.2))
        bought = sum(p.gallons for p in plan.purchases)
        self.assertAlmostEqual(bought - plan.fuel_left_gallons, 290)
        self.assertEqual(plan.money_spent_at_pump - plan.fuel_left_value, plan.trip_fuel_cost)

    def test_matches_brute_force_optimum_on_random_routes(self):
        rng = random.Random(7)
        for _ in range(300):
            total = rng.randrange(30, 160) * 10
            miles = sorted(rng.sample(range(10, total, 10), rng.randrange(2, min(14, total // 10 - 1))))
            stops = [stop(m, rng.choice([2.6, 2.8, 3.0, 3.2, 3.4, 3.6])) for m in miles]
            start_price = rng.choice([2.7, 3.1, 3.5])
            expected = brute_force_min_spend(stops, total, start_price)
            try:
                plan = plan_fuel(stops, total, stop(0, start_price))
            except NoFuelInRange:
                self.assertIsNone(expected)
                continue
            self.assertIsNotNone(expected)
            spent = sum((p.stop.price * Decimal(repr(p.gallons)) for p in plan.purchases), Decimal(0))
            self.assertAlmostEqual(float(spent), float(expected), places=6, msg=f"{total=} {stops=}")
