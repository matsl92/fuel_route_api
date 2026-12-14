# Fuel Route Optimization API

A Django REST API that plans the cheapest legal fuel stops for a long-haul truck trip across the US. Given a start and end location, it returns the driving route, an optimal sequence of fuel stops, and the total projected fuel cost — using real station pricing data and a single external routing call.

## How it works

1. **Geocode** the start/end locations (skipped entirely if coordinates are supplied instead of addresses).
2. **Route** the trip via [OSRM](http://project-osrm.org/) — one API call, returns distance, duration, and route geometry.
3. **Match** fuel stations within a 10-mile corridor of the route using a pre-built [BallTree](https://scikit-learn.org/stable/modules/neighbors.html) (haversine metric) over ~7,500 geocoded US truck stops — ~15ms per query.
4. **Plan stops** with a greedy strategy: at each fuel stop, buy just enough to reach the next cheaper station within range; if no cheaper station exists within range, fill up.

The vehicle is assumed to have a 500-mile max range, get 10 MPG, and start with a full tank (not counted in cost). A 10% safety buffer is applied, so the planner treats effective range as 450 miles.

## Quick start with Docker

```bash
git clone <repo-url>
cd fuel_route_api
docker compose up --build
```

The API is then at `http://localhost:8000/api/route/`. Try it from another terminal:

```bash
curl -X POST http://localhost:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": {"lat": 32.7767, "lng": -96.797}, "end": {"lat": 34.0522, "lng": -118.2437}}'
```

Run the tests in the container:

```bash
docker compose run --rm web python manage.py test
```

The image runs [gunicorn](https://gunicorn.org/) as a non-root user. These environment variables configure it:

| Variable | Default | Notes |
|---|---|---|
| `DJANGO_DEBUG` | `true` in the code, `false` in the image | `docker-compose.yml` sets it to `true` for local use |
| `DJANGO_SECRET_KEY` | none | Required when debug is off |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |

The API doesn't use the database, so the container doesn't run migrations. The Django admin won't work there without them.

## Quick start without Docker

```bash
# clone and enter the repo
git clone <repo-url>
cd fuel_route_api

# create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# install dependencies
pip install -r requirements.txt

# apply migrations
python manage.py migrate

# run the server
python manage.py runserver
```

Requires **Python 3.12+** (Django 6.0 dependency). The server loads and indexes the fuel station dataset once at startup (`routing/apps.py`), so the first request after boot has no extra latency.

## API

### `POST /api/route/`

**Request body** — `start` and `end` each accept either a text address or `{"lat": ..., "lng": ...}` coordinates, and the two can be mixed:

```json
{
  "start": "Dallas, TX",
  "end": { "lat": 34.0522, "lng": -118.2437 }
}
```

**Response — `200 OK`**

```json
{
  "route": {
    "distance_miles": 1437.6,
    "duration_hours": 24.8,
    "geometry": [{ "lat": 32.7767, "lng": -96.797 }, "..."]
  },
  "fuel_stops": [
    {
      "name": "ALLSUPS CONVENIENCE STORE #2283",
      "address": "I-20, EXIT 73",
      "city": "Wickett",
      "state": "TX",
      "lat": 31.5689,
      "lng": -103.0037,
      "price_per_gallon": 2.899,
      "gallons_purchased": 16.2,
      "cost": 46.96,
      "mile_marker": 394
    }
  ],
  "total_fuel_cost": 285.72,
  "total_gallons_purchased": 98.8,
  "vehicle_assumptions": {
    "max_range_miles": 500,
    "effective_range_miles": 450,
    "mpg": 10,
    "starts_with_full_tank": true
  }
}
```

For trips that fit within the effective range, `fuel_stops` is an empty array and both cost fields are `0`.

**Error responses**

| Status | Meaning |
|---|---|
| `400` | Malformed or missing input (e.g. missing `end`, blank address string, lat/lng out of range) |
| `422` | Trip is geographically valid but unreachable without refueling — no station found within range of a required stretch |
| `502` | An upstream service (OSRM routing or Nominatim geocoding) failed or returned no results |

## Design notes

- **Greedy refueling strategy**: at each stop, the planner looks ahead within the remaining effective range. If a cheaper station exists ahead, it buys only enough fuel to coast there; otherwise it fills the tank. This consistently beats a naive "always fill up" strategy (~33% cheaper in simulation).
- **Floating-point safety**: gallons needed are rounded to one decimal *before* the "do we need to stop here" check, which prevents phantom near-zero stops caused by floating-point drift accumulated across thousands of route segments. See `routing/tests/test_refuel.py::FloatDriftRegressionTest`.
- **Performance**: station lookup uses a BallTree built once at startup rather than a per-request linear scan, which was ~1,400x faster in benchmarking (15ms vs. ~20.7s for a naive nested loop over the full station list).

## Testing

```bash
python manage.py test
```

24 tests covering input validation, geometry normalization, the greedy refueling algorithm (including the float-drift regression case), error handling, and view-level integration. Tests that require live network access to OSRM/Nominatim are skipped in network-restricted environments but the corresponding error-handling paths are covered separately.

## Project structure

```
fuel_route_api/
├── manage.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── data/
│   └── fuel_stations_final.csv      # ~7,500 geocoded US fuel stations
├── fuel_route_api/                  # Django project config
│   ├── settings.py
│   └── urls.py
└── routing/                         # app
    ├── apps.py                      # loads CSV + builds BallTree at startup
    ├── views.py                     # RouteView (POST /api/route/)
    ├── serializers.py               # request/response validation
    ├── urls.py
    ├── services/
    │   ├── geocoding.py             # Nominatim integration
    │   ├── osrm.py                  # OSRM routing integration
    │   ├── stations.py              # BallTree singleton + corridor matching
    │   ├── refuel.py                # greedy fuel-stop planning algorithm
    │   └── exceptions.py
    └── tests/
        ├── test_refuel.py
        └── test_views.py
```

## Data source

Station pricing data was provided as a flat CSV (truckstop name, address, city, state, rack ID, retail price) without coordinates. Coordinates were geocoded via Nominatim and merged into `data/fuel_stations_final.csv` (7,531 US stations after dropping ~620 non-US rows; coverage is 100%).
