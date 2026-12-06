from django.urls import path
from django.views.generic import RedirectView

from fuelroute import views

urlpatterns = [
    path("", RedirectView.as_view(url="/map/?start=New+York,+NY&finish=Los+Angeles,+CA"), name="home"),
    path("api/v1/route/", views.RoutePlanView.as_view(), name="route-plan"),
    path("api/v1/route/geojson/", views.RouteGeoJSONView.as_view(), name="route-geojson"),
    path("map/", views.route_map, name="route-map"),
]
