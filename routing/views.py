import hashlib

from django.core.cache import cache
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .serializers import RouteRequestSerializer
from .services.geocoding import geocode
from .services.osrm import get_route
from .services.stations import get_index
from .services.refuel import plan_refueling, MAX_RANGE_MILES, EFFECTIVE_RANGE_MILES, MPG
from .services.exceptions import GeocodingError, OSRMError, NoReachableStationError

CACHE_TIMEOUT = 3600  # seconds


class RouteView(APIView):
    def post(self, request):
        serializer = RouteRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        start_loc = serializer.validated_data['start']
        end_loc = serializer.validated_data['end']

        # Resolve text addresses to coordinates (0–2 geocoding calls per request).
        try:
            start_lat, start_lng = _resolve_coords(start_loc)
            end_lat, end_lng = _resolve_coords(end_loc)
        except GeocodingError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        cache_key = _make_cache_key(start_lat, start_lng, end_lat, end_lng)
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached)

        # Single OSRM call for the full route.
        try:
            route_data = get_route(start_lat, start_lng, end_lat, end_lng)
        except OSRMError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        stops = get_index().find_corridor_stations(route_data['geometry'])

        try:
            refuel_result = plan_refueling(stops, route_data['distance_miles'])
        except NoReachableStationError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)

        response_body = {
            'route': {
                'distance_miles': round(route_data['distance_miles'], 1),
                'duration_hours': round(route_data['duration_hours'], 1),
                # Normalize from OSRM's [lng, lat] to {lat, lng} objects.
                'geometry': [
                    {'lat': c[1], 'lng': c[0]} for c in route_data['geometry']
                ],
            },
            'fuel_stops': refuel_result['fuel_stops'],
            'total_fuel_cost': refuel_result['total_fuel_cost'],
            'total_gallons_purchased': refuel_result['total_gallons_purchased'],
            'vehicle_assumptions': {
                'max_range_miles': MAX_RANGE_MILES,
                'effective_range_miles': EFFECTIVE_RANGE_MILES,
                'mpg': MPG,
                'starts_with_full_tank': True,
            },
        }

        cache.set(cache_key, response_body, CACHE_TIMEOUT)
        return Response(response_body)


def _resolve_coords(loc: dict) -> tuple[float, float]:
    if loc['type'] == 'coords':
        return loc['lat'], loc['lng']
    return geocode(loc['value'])


def _make_cache_key(start_lat, start_lng, end_lat, end_lng) -> str:
    raw = f'{start_lat:.6f},{start_lng:.6f},{end_lat:.6f},{end_lng:.6f}'
    return 'route:' + hashlib.md5(raw.encode()).hexdigest()
