from unittest.mock import patch, MagicMock
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from routing.services.exceptions import GeocodingError, OSRMError, NoReachableStationError

ROUTE_URL = '/api/route/'

MOCK_ROUTE = {
    'distance_miles': 600.0,
    'duration_hours': 9.0,
    'geometry': [[-96.797, 32.776], [-100.0, 33.0], [-118.243, 34.052]],
}

MOCK_STOPS = [
    {
        'name': 'Test Stop', 'address': '123 Hwy', 'city': 'Midland',
        'state': 'TX', 'lat': 31.99, 'lng': -102.07,
        'price': 3.5, 'mile_marker': 300.0,
    }
]


def _patch_services(route=None, stops=None, geocode_side_effect=None, osrm_side_effect=None):
    """Helper returning a dict of context manager patches."""
    return {
        'route': patch('routing.views.get_route', return_value=route or MOCK_ROUTE),
        'index': patch(
            'routing.views.get_index',
            return_value=MagicMock(find_corridor_stations=MagicMock(return_value=stops or MOCK_STOPS)),
        ),
        'geocode': patch('routing.views.geocode', side_effect=geocode_side_effect),
        'osrm': patch('routing.views.get_route', side_effect=osrm_side_effect),
    }


class RouteViewValidationTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()

    def test_missing_start_returns_400(self):
        resp = self.client.post(ROUTE_URL, {'end': 'Los Angeles, CA'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('start', resp.data)

    def test_missing_end_returns_400(self):
        resp = self.client.post(ROUTE_URL, {'start': 'Dallas, TX'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('end', resp.data)

    def test_malformed_coords_missing_lat_returns_400(self):
        resp = self.client.post(ROUTE_URL, {'start': {'lng': -96.0}, 'end': 'LA'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_malformed_coords_missing_lng_returns_400(self):
        resp = self.client.post(ROUTE_URL, {'start': {'lat': 32.0}, 'end': 'LA'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_out_of_range_lat_returns_400(self):
        resp = self.client.post(
            ROUTE_URL,
            {'start': {'lat': 999.0, 'lng': -96.0}, 'end': 'LA'},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_out_of_range_lng_returns_400(self):
        resp = self.client.post(
            ROUTE_URL,
            {'start': {'lat': 32.0, 'lng': -999.0}, 'end': 'LA'},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_empty_string_location_returns_400(self):
        resp = self.client.post(ROUTE_URL, {'start': '  ', 'end': 'LA'}, format='json')
        self.assertEqual(resp.status_code, 400)


class RouteViewSuccessTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()

    @patch('routing.views.get_route', return_value=MOCK_ROUTE)
    @patch('routing.views.get_index')
    @patch('routing.views.geocode', side_effect=[(32.776, -96.797), (34.052, -118.243)])
    def test_text_addresses_returns_200(self, mock_geocode, mock_get_index, mock_get_route):
        mock_get_index.return_value.find_corridor_stations.return_value = MOCK_STOPS
        resp = self.client.post(
            ROUTE_URL, {'start': 'Dallas, TX', 'end': 'Los Angeles, CA'}, format='json'
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('route', resp.data)
        self.assertIn('fuel_stops', resp.data)
        self.assertIn('total_fuel_cost', resp.data)
        self.assertIn('vehicle_assumptions', resp.data)

    @patch('routing.views.get_route', return_value=MOCK_ROUTE)
    @patch('routing.views.get_index')
    def test_coord_objects_skip_geocoding(self, mock_get_index, mock_get_route):
        mock_get_index.return_value.find_corridor_stations.return_value = MOCK_STOPS
        resp = self.client.post(
            ROUTE_URL,
            {'start': {'lat': 32.776, 'lng': -96.797}, 'end': {'lat': 34.052, 'lng': -118.243}},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        mock_get_route.assert_called_once()

    @patch('routing.views.get_route', return_value=MOCK_ROUTE)
    @patch('routing.views.get_index')
    def test_geometry_uses_lat_lng_objects(self, mock_get_index, mock_get_route):
        mock_get_index.return_value.find_corridor_stations.return_value = MOCK_STOPS
        resp = self.client.post(
            ROUTE_URL,
            {'start': {'lat': 32.776, 'lng': -96.797}, 'end': {'lat': 34.052, 'lng': -118.243}},
            format='json',
        )
        first_point = resp.data['route']['geometry'][0]
        self.assertIn('lat', first_point)
        self.assertIn('lng', first_point)
        self.assertNotIsInstance(first_point, list)

    @patch('routing.views.get_route', return_value=MOCK_ROUTE)
    @patch('routing.views.get_index')
    def test_cached_response_returned_on_repeat(self, mock_get_index, mock_get_route):
        mock_get_index.return_value.find_corridor_stations.return_value = MOCK_STOPS
        payload = {
            'start': {'lat': 32.776, 'lng': -96.797},
            'end': {'lat': 34.052, 'lng': -118.243},
        }
        self.client.post(ROUTE_URL, payload, format='json')
        self.client.post(ROUTE_URL, payload, format='json')
        # OSRM should only be called once; second request hits cache.
        self.assertEqual(mock_get_route.call_count, 1)


class RouteViewErrorTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()

    @patch('routing.views.geocode', side_effect=GeocodingError('Geocoding failed'))
    def test_geocoding_failure_returns_502(self, _):
        resp = self.client.post(
            ROUTE_URL, {'start': 'Nowhere, XX', 'end': 'LA'}, format='json'
        )
        self.assertEqual(resp.status_code, 502)

    @patch('routing.views.get_route', side_effect=OSRMError('OSRM down'))
    @patch('routing.views.geocode', return_value=(32.776, -96.797))
    def test_osrm_failure_returns_502(self, _, __):
        resp = self.client.post(
            ROUTE_URL, {'start': 'Dallas, TX', 'end': 'LA'}, format='json'
        )
        self.assertEqual(resp.status_code, 502)

    @patch('routing.views.get_route', return_value=MOCK_ROUTE)
    @patch('routing.views.get_index')
    def test_no_reachable_station_returns_422(self, mock_get_index, _):
        mock_get_index.return_value.find_corridor_stations.return_value = []
        resp = self.client.post(
            ROUTE_URL,
            {'start': {'lat': 32.776, 'lng': -96.797}, 'end': {'lat': 34.052, 'lng': -118.243}},
            format='json',
        )
        self.assertEqual(resp.status_code, 422)
