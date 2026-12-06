"""Where to buy fuel along a route so the trip costs as little as possible.

The route is a line from mile 0 to `total_miles`; truck stops sit at a mile along it, each with a price. The truck
holds `capacity` gallons (500 miles at 10 mpg = 50 gallons) and leaves the start with a full tank, priced at the
cheapest stop near the start.

Greedy rule, optimal for this "fill any amount at any stop" problem:
  * At a stop, look ahead within one tank's range. If a cheaper stop is in range, buy only enough to reach the first
    cheaper one, and go there.
  * Otherwise, if the destination is in range, buy only enough to reach it.
  * Otherwise, fill the tank here (nothing ahead in range is cheaper) and go to the cheapest stop in range.
Fuel is used first-in, first-out, so the trip's cost is the cost of the gallons actually burned. Fuel still in the
tank at the end is reported separately rather than charged to this trip.
"""
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

EPS = 1e-9
CENT = Decimal("0.01")


class NoFuelInRange(Exception):
    """A stretch of the route is longer than one tank with no truck stop in it."""

    def __init__(self, at_mile: float, range_miles: float):
        super().__init__(f"No truck stop within {range_miles:g} miles after mile {at_mile:.1f} of the route.")
        self.at_mile = at_mile


@dataclass(frozen=True)
class Stop:
    mile: float              # distance along the route from the start
    price: Decimal           # USD per gallon
    station: Any = None      # whatever the caller wants back (e.g. a dict with name and address)
    off_route_miles: float = 0.0


@dataclass
class Purchase:
    stop: Stop
    gallons: float
    fuel_on_arrival: float
    kind: str = "refuel"     # "start" for the full tank at departure

    @property
    def cost(self) -> Decimal:
        return money(self.stop.price * Decimal(repr(self.gallons)))


@dataclass
class FuelPlan:
    total_miles: float
    purchases: list[Purchase] = field(default_factory=list)
    fuel_used_gallons: float = 0.0
    trip_fuel_cost: Decimal = Decimal("0")      # cost of the gallons burned on this trip
    fuel_left_gallons: float = 0.0
    fuel_left_value: Decimal = Decimal("0")

    @property
    def money_spent_at_pump(self) -> Decimal:
        return sum((p.cost for p in self.purchases), Decimal("0"))


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def plan_fuel(stops: list[Stop], total_miles: float, start: Stop, capacity_gallons: float = 50,
              miles_per_gallon: float = 10) -> FuelPlan:
    """Cheapest fuel plan for a trip of `total_miles`. `stops` must be sorted by mile."""
    range_miles = capacity_gallons * miles_per_gallon
    stops = [s for s in stops if EPS < s.mile < total_miles - EPS]
    miles = [s.mile for s in stops]

    plan = FuelPlan(total_miles=total_miles, fuel_used_gallons=total_miles / miles_per_gallon)
    tank: deque[list] = deque()          # [gallons, price] batches, oldest first
    burned_cost = Decimal("0")

    def buy(at: Stop, gallons: float, fuel_before: float, kind: str = "refuel"):
        if gallons > EPS:
            tank.append([gallons, at.price])
            plan.purchases.append(Purchase(at, gallons, fuel_before, kind))

    def drive(miles_to_go: float):
        nonlocal burned_cost
        need = miles_to_go / miles_per_gallon
        while need > EPS:
            batch = tank[0]
            take = min(batch[0], need)
            burned_cost += batch[1] * Decimal(repr(take))
            batch[0] -= take
            need -= take
            if batch[0] <= EPS:
                tank.popleft()

    def fuel() -> float:
        return sum(b[0] for b in tank)

    here, pos = start, 0.0
    buy(start, capacity_gallons, 0.0, kind="start")
    while True:
        lo, hi = bisect_right(miles, pos + EPS), bisect_right(miles, pos + range_miles + EPS)
        ahead = stops[lo:hi]
        cheaper = next((s for s in ahead if s.price < here.price), None)
        dest_in_range = total_miles - pos <= range_miles + EPS
        if cheaper:
            target = cheaper
        elif dest_in_range:
            buy(here, (total_miles - pos) / miles_per_gallon - fuel(), fuel())
            drive(total_miles - pos)
            break
        elif ahead:
            buy(here, capacity_gallons - fuel(), fuel())
            target = min(ahead, key=lambda s: (s.price, -s.mile))
        else:
            raise NoFuelInRange(pos, range_miles)
        buy(here, (target.mile - pos) / miles_per_gallon - fuel(), fuel())
        drive(target.mile - pos)
        here, pos = target, target.mile

    plan.trip_fuel_cost = money(burned_cost)
    plan.fuel_left_gallons = fuel()
    plan.fuel_left_value = money(sum((Decimal(repr(g)) * p for g, p in tank), Decimal("0")))
    return plan
