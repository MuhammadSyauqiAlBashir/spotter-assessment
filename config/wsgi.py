"""WSGI entry point. Also warms the in-memory truck-stop index and place list, so the first request is fast."""
import logging
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()


def _warm_up():
    try:
        from fuelroute.services import places, stations

        stations.get_index()
        places._load_places()
    except Exception as e:  # e.g. before `migrate`; the request path loads them lazily anyway
        logging.getLogger("fuelroute").warning("warm-up skipped: %s", e)


_warm_up()
