from rest_framework import serializers


class TripRequestSerializer(serializers.Serializer):
    start = serializers.CharField(max_length=200, trim_whitespace=True,
                                  help_text="'City, ST' (e.g. 'Dallas, TX') or 'lat,lon'")
    finish = serializers.CharField(max_length=200, trim_whitespace=True,
                                   help_text="'City, ST' (e.g. 'Chicago, IL') or 'lat,lon'")
