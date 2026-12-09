"""Application configuration (YAML + environment overrides). No secrets in here."""
from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_PORT = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServerCfg(_Section):
    host: str = "0.0.0.0"
    port: int = 8080


class DiscoveryCfg(_Section):
    enabled: bool = True               # announce the gateway on the LAN (mDNS) so Home Assistant finds it
    name: str | None = None            # instance name, default "Viessmann Local <hostname>"


class OptolinkCfg(_Section):
    transport: str = "serial"          # serial | mock (demo, no heating needed)
    port: str = DEFAULT_PORT
    baudrate: int = 4800
    response_timeout_s: float = 1.5
    retries: int = 2
    pause_s: float = 0.05
    reconnect_min_s: float = 2.0
    reconnect_max_s: float = 60.0
    session_idle_reinit_s: float = 20.0


class DeviceCfg(_Section):
    profiles_dir: str = "profiles"


class PollingCfg(_Section):
    enabled: bool = True
    intervals: dict[str, float] = Field(default_factory=dict)  # per group, seconds
    stale_factor: float = 3.0
    stale_min_s: float = 15.0


class AuthCfg(_Section):
    enabled: bool = True
    token_file: str = "data/api_token"   # created with mode 600 on first start


class WritesCfg(_Section):
    enabled: bool = False                # writes are OFF by default
    min_interval_s: float = 2.0
    audit_file: str = "data/audit.log"
    # Datapoint names released for a documented first test, in this local config only.
    # Equivalent to write.verified in the profile, but never ends up in git by accident.
    test_release: list[str] = Field(default_factory=list)


class ConsumptionCfg(_Section):
    enabled: bool = True
    oil_flow_l_per_h: float | None = None   # None = not configured, no litres shown
    heating_value_kwh_per_l: float = 10.0
    calibration_factor: float = 1.0
    state_file: str = "data/consumption.json"
    persist_interval_s: float = 60.0


class HistoryCfg(_Section):
    enabled: bool = True
    journal_file: str = "data/state-changes.log"   # when pumps, burner, modes and settings changed
    sample_interval_s: float = 60.0
    retention_h: float = 24.0


class LoggingCfg(_Section):
    level: str = "INFO"


class Settings(_Section):
    server: ServerCfg = ServerCfg()
    discovery: DiscoveryCfg = DiscoveryCfg()
    optolink: OptolinkCfg = OptolinkCfg()
    device: DeviceCfg = DeviceCfg()
    polling: PollingCfg = PollingCfg()
    auth: AuthCfg = AuthCfg()
    writes: WritesCfg = WritesCfg()
    consumption: ConsumptionCfg = ConsumptionCfg()
    history: HistoryCfg = HistoryCfg()
    logging: LoggingCfg = LoggingCfg()

    def path(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else BASE_DIR / p


def load_settings(path: str | os.PathLike | None = None) -> Settings:
    """Load config from $VLH_CONFIG, the given path or config/config.yaml (optional)."""
    cfg_path = Path(path or os.environ.get("VLH_CONFIG") or BASE_DIR / "config" / "config.yaml")
    data: dict = {}
    if cfg_path.exists():
        with open(cfg_path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    settings = Settings.model_validate(data)
    # Environment overrides for deployment convenience
    if os.environ.get("VLH_TRANSPORT"):
        settings.optolink.transport = os.environ["VLH_TRANSPORT"]
    if os.environ.get("VLH_PORT"):
        settings.server.port = int(os.environ["VLH_PORT"])
    if settings.optolink.transport == "mock":
        # Demo data must never mix with the counters of the real heating.
        if settings.consumption.state_file == "data/consumption.json":
            settings.consumption.state_file = "data/demo/consumption.json"
        if settings.writes.audit_file == "data/audit.log":
            settings.writes.audit_file = "data/demo/audit.log"
            settings.history.journal_file = "data/demo/state-changes.log"
    return settings
