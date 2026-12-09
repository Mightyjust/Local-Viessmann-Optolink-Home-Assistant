"""Constants for the Viessmann Local Heating Assistant integration."""
from datetime import timedelta

DOMAIN = "viessmann_local"
DEFAULT_PORT = 8080
SCAN_INTERVAL = timedelta(seconds=15)
REQUEST_TIMEOUT = 10
