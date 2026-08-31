"""Constants for the Speed Queen integration."""

from datetime import timedelta

DOMAIN = "speedqueen"

CONF_COUNTRY_CODE = "country_code"
CONF_PHONE = "phone"
CONF_DEVICE_ID = "device_id"
CONF_ORGANIZATION_ID = "organization_id"
CONF_GEO_BOUNDARY_ID = "geo_boundary_id"
CONF_ROOM_ID = "room_id"
CONF_ROOM_NAME = "room_name"

DEFAULT_COUNTRY_CODE = "1"
ROSTER_INTERVAL = timedelta(minutes=30)
