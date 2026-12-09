"""Constants for the Viessmann Local Heating Integration integration."""
from datetime import timedelta

DOMAIN = "viessmann_local"
CONF_GATEWAY_ID = "gateway_id"         # announced by the gateway (mDNS), keeps the entry linked when the IP changes
DEFAULT_PORT = 8080
SERVICE_TYPE = "_viessmann-local._tcp.local."
SCAN_INTERVAL = timedelta(seconds=15)
REQUEST_TIMEOUT = 10

DAYS = ("mo", "di", "mi", "do", "fr", "sa", "so")          # Monday first, as the gateway uses them
SWITCH_ROLES = ("party", "economy")                         # on/off roles shown as switches, not as selects


HW_PATH = "/hot-water"
