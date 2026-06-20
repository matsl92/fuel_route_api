import requests
from .exceptions import OSRMError

OSRM_BASE = 'http://router.project-osrm.org/route/v1/driving'
METERS_PER_MILE = 1609.344
SECONDS_PER_HOUR = 3600.0


def get_route(start_lat: float, start_lng: float, end_lat: float, end_lng: float) -> dict:
    """
    Call OSRM and return route data.

    Returns:
        {
            distance_miles: float,
            duration_hours: float,
            geometry: list of [lng, lat]  # raw OSRM order, converted in the view
        }
    """
    url = f'{OSRM_BASE}/{start_lng},{start_lat};{end_lng},{end_lat}'
    params = {'overview': 'full', 'geometries': 'geojson', 'steps': 'false'}
    try:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        raise OSRMError(f'OSRM request failed: {exc}') from exc

    if data.get('code') != 'Ok' or not data.get('routes'):
        raise OSRMError('OSRM returned no route')

    route = data['routes'][0]
    return {
        'distance_miles': route['distance'] / METERS_PER_MILE,
        'duration_hours': route['duration'] / SECONDS_PER_HOUR,
        'geometry': route['geometry']['coordinates'],  # list of [lng, lat]
    }
