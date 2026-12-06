"""Load the truck stops (data/stations.csv) so `python manage.py migrate` is the only setup step."""
from django.db import migrations


def load(apps, schema_editor):
    from fuelroute.loader import load_stations

    load_stations(apps.get_model("fuelroute", "FuelStation"))


def unload(apps, schema_editor):
    apps.get_model("fuelroute", "FuelStation").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("fuelroute", "0001_initial")]
    operations = [migrations.RunPython(load, unload)]
