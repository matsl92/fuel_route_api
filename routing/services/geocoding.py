import requests
from .exceptions import GeocodingError

NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search'
USER_AGENT = 'fuel-route-api/1.0'


def geocode(query: str) -> tuple[float, float]:
    """Return (lat, lng) for a US address string via Nominatim."""
    params = {'q': query, 'format': 'json', 'country_codes': 'us', 'limit': 1}
    headers = {'User-Agent': USER_AGENT}
    try:
        resp = requests.get(NOMINATIM_URL, params=params, headers=headers, timeout=10)
        resp.raise_for_status()
        results = resp.json()
    except requests.RequestException as exc:
        raise GeocodingError(f'Nominatim request failed: {exc}') from exc

    if not results:
        raise GeocodingError(f'No geocoding result for: {query!r}')

    return float(results[0]['lat']), float(results[0]['lon'])
