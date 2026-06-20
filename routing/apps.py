from pathlib import Path
from django.apps import AppConfig

DATA_DIR = Path(__file__).resolve().parent.parent / 'data'


class RoutingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'routing'

    def ready(self):
        from .services import stations
        stations.initialize(DATA_DIR / 'fuel_stations_final.csv')
