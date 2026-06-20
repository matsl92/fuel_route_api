"""
One-time script to enrich fuel-prices CSV with Latitude and Longitude.

CHANGES over v2:
  - Rolling 20-row average to track real pace (not a fixed upfront estimate)
  - Remaining time and 12h ETA displayed on every row
  - Row duration shown so you can spot backoff events at a glance

Run:
    pip install geopy pandas
    python geocode_stations_v3.py
"""

import pandas as pd
import time
import os
from collections import deque
from datetime import datetime, timedelta
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError, GeocoderRateLimited

INPUT_FILE       = "fuel-prices-for-be-assessment.csv"
OUTPUT_FILE      = "fuel-prices-with-coords.csv"
REQUEST_DELAY    = 1.1
RATE_LIMIT_WAITS = [10, 20, 40]
ROLLING_WINDOW   = 20

geocoder = Nominatim(user_agent="fuel_route_optimizer_v3", timeout=10)


def format_duration(seconds):
    """Turn a number of seconds into a human-readable string like '2h 41m' or '43m 12s'."""
    seconds = int(seconds)
    h, remainder = divmod(seconds, 3600)
    m, s = divmod(remainder, 60)
    if h > 0:
        return f"{h}h {m:02d}m"
    if m > 0:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def format_eta(seconds_remaining):
    """Return the wall-clock arrival time in 12h format e.g. '11:23 PM'."""
    eta = datetime.now() + timedelta(seconds=seconds_remaining)
    return eta.strftime("%I:%M %p").lstrip("0")


def safe_geocode(query):
    time.sleep(REQUEST_DELAY)

    for attempt, wait in enumerate(RATE_LIMIT_WAITS, start=1):
        try:
            return geocoder.geocode(query, country_codes="us")

        except GeocoderRateLimited:
            print(f"    ⚠ Rate limited. Waiting {wait}s before retry {attempt}/{len(RATE_LIMIT_WAITS)}...")
            time.sleep(wait)

        except GeocoderTimedOut:
            print(f"    ⚠ Timed out. Retrying...")
            time.sleep(2)

        except GeocoderServiceError as e:
            print(f"    ⚠ Service error: {e}")
            return None

    return None


def geocode_row(row):
    city  = str(row["City"]).strip()
    state = str(row["State"]).strip()
    addr  = str(row["Address"]).strip()

    queries = [
        f"{addr}, {city}, {state}, USA",
        f"{city}, {state}, USA",
    ]

    for query in queries:
        location = safe_geocode(query)
        if location:
            return round(location.latitude, 6), round(location.longitude, 6)

    return None, None


def load_progress(df):
    if not os.path.exists(OUTPUT_FILE):
        df["Latitude"]  = None
        df["Longitude"] = None
        return df, set()

    done = pd.read_csv(OUTPUT_FILE)
    df["Latitude"]  = done["Latitude"].values  if "Latitude"  in done.columns else None
    df["Longitude"] = done["Longitude"].values if "Longitude" in done.columns else None

    done_indices = set(df.index[df["Latitude"].notna()])
    print(f"Resuming — {len(done_indices)} / {len(df)} rows already geocoded.\n")
    return df, done_indices


def main():
    df = pd.read_csv(INPUT_FILE)
    df.columns = df.columns.str.strip()

    df, done_indices = load_progress(df)

    total     = len(df)
    success   = 0
    failed    = 0
    durations = deque(maxlen=ROLLING_WINDOW)  # keeps only the last 20 row times

    for idx, row in df.iterrows():
        if idx in done_indices:
            continue

        row_start = time.time()
        lat, lng  = geocode_row(row)
        row_time  = time.time() - row_start

        durations.append(row_time)

        df.at[idx, "Latitude"]  = lat
        df.at[idx, "Longitude"] = lng

        if lat is not None:
            success += 1
            status = f"✓  {lat:.4f}, {lng:.4f}"
        else:
            failed += 1
            status = "✗  not found"

        done_so_far    = len(done_indices) + success + failed
        rows_left      = total - done_so_far
        rolling_avg    = sum(durations) / len(durations)
        secs_remaining = rows_left * rolling_avg

        city_label  = f"{str(row['City']).strip()}, {str(row['State']).strip()}"
        timing_info = (
            f"{row_time:.1f}s this row  |  "
            f"avg {rolling_avg:.1f}s (last {len(durations)})  |  "
            f"~{format_duration(secs_remaining)} left  |  "
            f"ETA {format_eta(secs_remaining)}"
        )

        print(f"[{done_so_far}/{total}] {city_label} — {status}")
        print(f"    {timing_info}")

        df.to_csv(OUTPUT_FILE, index=False)

    print(f"\nFinished. {success} geocoded, {failed} not found.")
    print(f"Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()