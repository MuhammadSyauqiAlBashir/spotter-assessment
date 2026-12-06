# Truck fuel route planner (Django)

An API that takes a start and a finish anywhere in the USA and returns:

- the **route** (GeoJSON line, distance, driving time),
- the **cheapest places to fuel up** along it, for a truck with a **500-mile range** at **10 mpg** (50-gallon tank),
  including how many gallons to buy at each stop,
- the **total fuel cost** of the trip,
- a **map** of the route and the stops (`map_url`, plus a GeoJSON version for any map tool).

Each new trip makes **one** call to a free routing API. Repeated trips are answered from a cache with **zero** calls.

![New York to Los Angeles](docs/map-new-york-los-angeles.png)

## Quick start

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate          # creates the database and loads the 6,622 truck stops
python manage.py runserver
```

Then open http://127.0.0.1:8000/api/v1/route/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA
or the map at http://127.0.0.1:8000/map/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA.

It works **without any API key**, using the public OSRM server. For truck routing and address lookup, add a free
OpenRouteService key (from [HeiGIT](https://account.heigit.org/signup)) to a `.env` file (see `.env.example`):

```
ORS_API_KEY=your-key
```

Tests (no network needed, they use a recorded route): `python manage.py test`

A Postman collection with ready-made requests is in `docs/postman_collection.json`.

## API

### `GET /api/v1/route/?start=…&finish=…` (or `POST` the same fields as JSON)

`start` / `finish` accept:
- `City, ST` or `City, State`, e.g. `Dallas, TX`, `saint louis, missouri` (looked up offline, no API call),
- `lat,lon`, e.g. `40.7128,-74.0060`,
- anything else (a street address) is geocoded by OpenRouteService when a key is set (1 extra call).

Places outside the USA are refused with `400`.

Response (Dallas → Chicago, shortened):

```json
{
  "start":  {"query": "Dallas, TX", "name": "Dallas, TX", "lat": 32.793333, "lon": -96.766513, "resolved_by": "us-census-places"},
  "finish": {"query": "Chicago, IL", "name": "Chicago, IL", "lat": 41.837045, "lon": -87.684939, "resolved_by": "us-census-places"},
  "vehicle": {"max_range_miles": 500, "miles_per_gallon": 10, "tank_gallons": 50.0},
  "route": {"distance_miles": 921.9, "duration_hours": 18.06, "provider": "openrouteservice (driving-hgv)",
            "geometry": {"type": "LineString", "coordinates": [[-96.76642, 32.79325], "..."]}},
  "start_fill": {"station": {"name": "RaceTrac #2626", "address": "I-20 Exit 472", "city": "Dallas", "state": "TX", "...": "..."},
                 "price_per_gallon": "2.864", "gallons": 50.0, "cost": "143.20"},
  "fuel_stops": [
    {"stop_number": 1, "route_mile": 348.0, "station": {"name": "RAPID ROBERTS #122", "city": "Joplin", "state": "MO", "...": "..."},
     "price_per_gallon": "2.899", "gallons": 34.8, "cost": "100.87", "fuel_on_arrival_gallons": 15.2, "off_route_miles": 2.1},
    {"stop_number": 2, "route_mile": 627.6, "station": {"name": "QUIKTRIP #605", "city": "Saint Louis", "state": "MO", "...": "..."},
     "price_per_gallon": "2.899", "gallons": 7.39, "cost": "21.43", "fuel_on_arrival_gallons": 22.04, "off_route_miles": 1.3}
  ],
  "summary": {"total_fuel_cost": "265.50", "fuel_used_gallons": 92.19, "number_of_fuel_stops": 2,
              "money_spent_at_pump": "265.50", "fuel_left_on_arrival_gallons": 0, "currency": "USD"},
  "meta": {"cached": false, "routing_api_calls": 1, "geocoding_api_calls": 0, "map_api_calls_total": 1,
           "truck_stops_on_route": 133, "corridor_miles": 3, "elapsed_ms": 1263.0},
  "map_url": "http://127.0.0.1:8000/map/?start=Dallas%2C+TX&finish=Chicago%2C+IL",
  "geojson_url": "http://127.0.0.1:8000/api/v1/route/geojson/?start=Dallas%2C+TX&finish=Chicago%2C+IL"
}
```

Errors: `400` bad or missing input (with the field), `422` a stretch of road longer than 500 miles without a truck
stop, `502` the routing service failed.

### `GET /api/v1/route/geojson/?start=…&finish=…`
The same trip as a GeoJSON `FeatureCollection` (route line, start, finish, every fuel stop). Uses the cached plan.

### `GET /map/?start=…&finish=…`
An HTML page (Leaflet + OpenStreetMap) with the route, numbered fuel stops and the cost breakdown. Uses the cached plan.

## How it works

1. **Truck stops are placed on the map once, ahead of time.** The price file has highway-exit addresses
   ("I-44, EXIT 283 & US-69") but no coordinates, so `tools/build_station_coords.py` places each stop at the centre of
   its city using free public data: the US Census Bureau Gazetteer (places + townships, public domain) and GeoNames
   (small communities, CC BY 4.0). 6,622 of the 6,626 US stops are placed. The result is committed as
   `data/stations.csv` and loaded by `migrate`, so no geocoding API is ever called for stops. A stop listed several
   times is kept once, at its lowest price. Canadian stops are left out (the route is always inside the USA).
2. **Locations**: `City, ST` is matched against the Census places list offline; `lat,lon` is used as is.
3. **One routing call** (`fuelroute/services/routing.py`): OpenRouteService's truck profile (`driving-hgv`) when a
   key is set, otherwise OSRM. If OpenRouteService fails, OSRM is tried as a backup. The route is cached on disk by its
   rounded start/finish coordinates.
4. **Stops along the route** (`fuelroute/services/stations.py`): the route is densified to a point every half mile,
   and a KD-tree finds every truck stop within 3 miles of it and the mile where it meets the route. If some stretch
   has no stop within 500 miles, the corridor widens to 10, then 25 miles.
5. **Cheapest fuel plan** (`fuelroute/services/planner.py`), the classic greedy rule:
   at each stop, if a cheaper stop is within range, buy just enough to reach it; otherwise, if the destination is in
   range, buy just enough to finish; otherwise fill the tank and go to the cheapest stop in range. A test checks it
   against an exact dynamic-programming optimum on 300 random routes.
6. **Total cost** = the gallons burned on the trip (distance ÷ 10 mpg), each priced at the stop where it was bought
   (first in, first out). Fuel still in the tank on arrival is reported separately, not charged to the trip.

## Assumptions

- The truck **starts with a full tank**, priced at the cheapest truck stop within 25 miles of the start.
- A stop's position is its city centre, so `off_route_miles` is approximate (the file has no exact positions).
  Detours to reach a stop are not added to the distance.
- "Optimal" means lowest fuel cost. Many small top-ups can be cheaper than few big fills; the plan follows cost.
- Without a key, OSRM routes as a car; on US interstates the route is practically the same as the truck route.

## Speed

Measured on a small VPS with an OpenRouteService key:

| Trip | First request | Repeated |
|---|---|---|
| Dallas → Chicago (922 mi) | 1.3 s | 10 ms |
| New York → Los Angeles (2,793 mi) | 2.4 s | 5 ms |
| Seattle → Miami (3,306 mi) | 1.9 s | 18 ms |

Almost all of the first-request time is the routing API call. The truck-stop index and place list are loaded once per
process (warmed at start-up in `config/wsgi.py`).

## Project layout

```
config/                    settings (all secrets from the environment), urls, wsgi
fuelroute/
  models.py                FuelStation
  views.py                 API, GeoJSON and map views (Django REST Framework)
  services/places.py       start/finish text -> point in the USA
  services/routing.py      OpenRouteService / OSRM, cached
  services/stations.py     in-memory KD-tree of truck stops, stops along a route
  services/planner.py      cheapest refuelling plan
  services/trip.py         puts it together, builds the response, caches it
  templates/fuelroute/map.html
  tests/                   planner (incl. brute-force check), places, geometry, API with a recorded route
data/                      the provided price file, the placed stations, US Census places
tools/build_station_coords.py   one-time placement of the truck stops
docs/postman_collection.json
```

## Data credits

Fuel prices: the file provided with the assignment. US Census Bureau 2025 Gazetteer files (public domain).
GeoNames (CC BY 4.0, https://www.geonames.org). Routing: openrouteservice by HeiGIT, OSRM. Map tiles © OpenStreetMap
contributors.
