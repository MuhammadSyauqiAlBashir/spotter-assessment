"""Load data/stations.csv (truck stops with prices and positions) into the database."""
import csv
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db import transaction

STATIONS_CSV = Path(settings.BASE_DIR) / "data" / "stations.csv"


def load_stations(model, path: Path = STATIONS_CSV) -> int:
    """Replace every FuelStation with the rows of the CSV. `model` is passed in so migrations can use it too."""
    rows = []
    with Path(path).open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append(model(
                opis_id=int(r["opis_id"]), name=r["name"], address=r["address"], city=r["city"], state=r["state"],
                price=Decimal(r["price"]), lat=float(r["lat"]), lon=float(r["lon"]), location_source=r["source"],
            ))
    with transaction.atomic():
        model.objects.all().delete()
        model.objects.bulk_create(rows, batch_size=1000)
    return len(rows)
