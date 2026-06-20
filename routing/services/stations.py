import math
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.neighbors import BallTree

EARTH_RADIUS_MILES = 3958.8
CORRIDOR_RADIUS_MILES = 10.0

_index: 'StationIndex | None' = None


class StationIndex:
    def __init__(self, csv_path: Path):
        df = pd.read_csv(csv_path, usecols=[
            'Truckstop Name', 'Address', 'City', 'State', 'Retail Price', 'Latitude', 'Longitude'
        ])
        df.columns = ['name', 'address', 'city', 'state', 'price', 'lat', 'lng']
        self._df = df.reset_index(drop=True)

        coords_rad = np.radians(self._df[['lat', 'lng']].values)
        self._tree = BallTree(coords_rad, metric='haversine')

    def find_corridor_stations(self, route_coords: list) -> list[dict]:
        """
        route_coords: list of [lng, lat] pairs from OSRM.
        Returns stations within 10 miles of the route, each with a mile_marker
        equal to the cumulative route distance at the nearest route point.
        Sorted by mile_marker ascending.
        """
        latlng = [(c[1], c[0]) for c in route_coords]
        mile_markers = _compute_mile_markers(latlng)

        points_rad = np.radians(np.array(latlng))
        radius_rad = CORRIDOR_RADIUS_MILES / EARTH_RADIUS_MILES

        indices_list, dist_list = self._tree.query_radius(
            points_rad, r=radius_rad, return_distance=True
        )

        # For each station, record the mile marker of the nearest route point.
        station_mm: dict[int, float] = {}
        station_min_dist: dict[int, float] = {}

        for route_idx, (s_indices, dists) in enumerate(zip(indices_list, dist_list)):
            mm = mile_markers[route_idx]
            for s_idx, d in zip(s_indices, dists):
                s_idx = int(s_idx)
                if s_idx not in station_min_dist or d < station_min_dist[s_idx]:
                    station_min_dist[s_idx] = d
                    station_mm[s_idx] = mm

        result = []
        for s_idx, mm in station_mm.items():
            row = self._df.iloc[s_idx]
            result.append({
                'name': row['name'],
                'address': row['address'],
                'city': row['city'],
                'state': row['state'],
                'lat': float(row['lat']),
                'lng': float(row['lng']),
                'price': float(row['price']),
                'mile_marker': mm,
            })

        result.sort(key=lambda s: s['mile_marker'])
        return result


def _compute_mile_markers(latlng_points: list[tuple[float, float]]) -> list[float]:
    """Cumulative haversine distance in miles for each point along the route."""
    markers = [0.0]
    for i in range(1, len(latlng_points)):
        lat1, lng1 = math.radians(latlng_points[i - 1][0]), math.radians(latlng_points[i - 1][1])
        lat2, lng2 = math.radians(latlng_points[i][0]), math.radians(latlng_points[i][1])
        dlat = lat2 - lat1
        dlng = lng2 - lng1
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
        markers.append(markers[-1] + 2 * math.asin(math.sqrt(a)) * EARTH_RADIUS_MILES)
    return markers


def initialize(csv_path: Path) -> None:
    global _index
    _index = StationIndex(csv_path)


def get_index() -> StationIndex:
    if _index is None:
        raise RuntimeError('Station index has not been initialized')
    return _index
