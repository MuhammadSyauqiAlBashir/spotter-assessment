from django.db import models


class FuelStation(models.Model):
    """One truck stop from the fuel-price file, placed on the map once by tools/build_station_coords.py."""

    opis_id = models.PositiveIntegerField(unique=True, help_text="OPIS Truckstop ID from the price file")
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2, db_index=True)
    price = models.DecimalField(max_digits=10, decimal_places=8, help_text="Retail price, USD per gallon")
    lat = models.FloatField()
    lon = models.FloatField()
    location_source = models.CharField(max_length=20, help_text="Where the position comes from (city centre)")

    class Meta:
        ordering = ["opis_id"]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state}) ${self.price}"
