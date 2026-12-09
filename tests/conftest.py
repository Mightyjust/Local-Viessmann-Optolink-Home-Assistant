import shutil
from pathlib import Path

import pytest
import yaml

from app.devices.profile import load_profile
from app.optolink.client import ClientConfig, OptolinkClient
from app.optolink.mock import MockTransport, build_demo_memory

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles" / "20c8-vplusho1.yaml"


@pytest.fixture
def profile():
    return load_profile(PROFILE)


@pytest.fixture
def memory():
    return build_demo_memory(0.0)


@pytest.fixture
def transport(memory):
    return MockTransport(memory)


@pytest.fixture
def client(transport):
    cfg = ClientConfig(response_timeout_s=0.15, init_timeout_s=0.5, retries=2, pause_s=0.0,
                       reconnect_min_s=0.1, reconnect_max_s=0.4)
    c = OptolinkClient(lambda: transport, cfg)
    c.start()
    yield c
    c.stop()


@pytest.fixture
def profiles_dir(tmp_path):
    """Profile directory with the circuit setpoint released for writing (tests only)."""
    d = tmp_path / "profiles"
    d.mkdir()
    data = yaml.safe_load(PROFILE.read_text(encoding="utf-8"))
    for dp in data["datapoints"]:
        if dp.get("write"):
            dp["write"]["verified"] = dp["name"] in ("room_setpoint_normal_m2", "operating_mode_m2", "schedule_dhw_mi", "party_m2", "party_setpoint_m2", "holiday_start_m2", "holiday_end_m2")
    (d / "p.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return d
