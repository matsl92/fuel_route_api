from rest_framework import serializers


class LocationField(serializers.Field):
    """Accepts either a plain string address or a {lat, lng} coordinate object."""

    def to_internal_value(self, data):
        if isinstance(data, str):
            if not data.strip():
                raise serializers.ValidationError('Location string must not be empty.')
            return {'type': 'text', 'value': data.strip()}

        if isinstance(data, dict):
            if 'lat' not in data or 'lng' not in data:
                raise serializers.ValidationError(
                    "Coordinate object must have both 'lat' and 'lng' keys."
                )
            try:
                lat = float(data['lat'])
                lng = float(data['lng'])
            except (TypeError, ValueError):
                raise serializers.ValidationError("'lat' and 'lng' must be numeric.")
            if not (-90 <= lat <= 90):
                raise serializers.ValidationError("'lat' must be between -90 and 90.")
            if not (-180 <= lng <= 180):
                raise serializers.ValidationError("'lng' must be between -180 and 180.")
            return {'type': 'coords', 'lat': lat, 'lng': lng}

        raise serializers.ValidationError(
            "Must be a string address or a coordinate object {\"lat\": ..., \"lng\": ...}."
        )

    def to_representation(self, value):
        return value


class RouteRequestSerializer(serializers.Serializer):
    start = LocationField()
    end = LocationField()
