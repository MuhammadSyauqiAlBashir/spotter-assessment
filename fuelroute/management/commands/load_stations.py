from pathlib import Path

from django.core.management.base import BaseCommand

from fuelroute.loader import STATIONS_CSV, load_stations
from fuelroute.models import FuelStation


class Command(BaseCommand):
    help = "Reload truck stops from data/stations.csv (migrate already does this once)."

    def add_arguments(self, parser):
        parser.add_argument("--csv", type=Path, default=STATIONS_CSV)

    def handle(self, *args, **opts):
        n = load_stations(FuelStation, opts["csv"])
        self.stdout.write(self.style.SUCCESS(f"Loaded {n} truck stops from {opts['csv']}"))
