import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.main import create_app
from app.optolink.mock import MockTransport, build_demo_memory
from app.services.gateway import Gateway


def make_settings(tmp_path, profiles_dir, *, writes=False, auth=True):
    s = Settings.model_validate({
        "optolink": {"transport": "mock", "response_timeout_s": 0.2, "pause_s": 0.0,
                     "reconnect_min_s": 0.1, "reconnect_max_s": 0.3, "retries": 1},
        "device": {"profiles_dir": str(profiles_dir)},
        "polling": {"intervals": {g: 0.3 for g in ("burner", "pumps", "faults", "temperatures", "mode", "counters", "settings")}},
        "auth": {"enabled": auth, "token_file": str(tmp_path / "token")},
        "writes": {"enabled": writes, "min_interval_s": 0, "audit_file": str(tmp_path / "audit.log")},
        "consumption": {"state_file": str(tmp_path / "cons.json"), "oil_flow_l_per_h": 2.0},
        "history": {"sample_interval_s": 1, "journal_file": str(tmp_path / "journal.log")},
    })
    return s


@pytest.fixture
def app_env(tmp_path, profiles_dir):
    def build(**kw):
        memory = build_demo_memory(0.0)
        tr = MockTransport(memory)
        gw = Gateway(make_settings(tmp_path, profiles_dir, **kw), transport_factory=lambda: tr)
        app = create_app(gw.settings, gateway=gw)
        return app, gw, tr, memory
    return build


def wait_for(fn, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    raise AssertionError("condition not met in time")


def auth(gw):
    return {"Authorization": f"Bearer {gw.token}"}


def ready(client, gw):
    wait_for(lambda: gw.heating and client.get("/api/v1/values", headers=auth(gw)).json().get("outside_temp", {}).get("available"))


def test_authentication_is_required_except_health(app_env):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        assert c.get("/api/v1/health").json()["auth_required"] is True
        assert c.get("/api/v1/values").status_code == 401
        assert c.get("/api/v1/values", headers={"Authorization": "Bearer wrong"}).status_code == 401
        ready(c, gw)
        r = c.get("/api/v1/values", headers=auth(gw))
        assert r.status_code == 200
        v = r.json()
        assert v["outside_temp"]["value"] == 3.5 and v["outside_temp"]["unit"] == "°C"
        assert v["outside_temp"]["stale"] is False and v["outside_temp"]["valid"] is True
        assert v["operating_mode_m2"]["value_label"] == "Heizen und Warmwasser"


def test_token_is_never_in_logs_or_responses(app_env, caplog):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        for path in ("status", "device", "diagnostics", "capabilities"):
            assert gw.token not in c.get(f"/api/v1/{path}", headers=auth(gw)).text
    assert gw.token not in caplog.text


def test_device_and_endpoints(app_env):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        h = auth(gw)
        dev = c.get("/api/v1/device", headers=h).json()
        assert dev["device_id"] == "20C8" and dev["family"] == "VPlusHO1" and dev["identified"]
        assert c.get("/api/v1/temperatures", headers=h).json()["boiler_temp"]["value"] == 58.0
        assert c.get("/api/v1/hot-water", headers=h).json()["setpoint"]["value"] == 55
        circuit = c.get("/api/v1/heating-circuits", headers=h).json()["m2"]
        assert circuit["room_setpoint_normal"]["value"] == 22 and circuit["heating_curve_slope"]["value"] == 1.2
        assert c.get("/api/v1/faults", headers=h).json()["active"] is False
        cons = c.get("/api/v1/consumption", headers=h).json()
        assert cons["calculated"] is True and cons["estimate"] is True
        assert c.get("/api/v1/datapoints", headers=h).json()["by_status"]["tested"] >= 10
        assert c.get("/api/v1/diagnostics", headers=h).json()["optolink"]["successes"] > 5


def test_writes_are_disabled_by_default(app_env):
    app, gw, tr, _ = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        r = c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_normal": 21}, headers=auth(gw))
        assert r.status_code == 403 and r.json()["detail"]["code"] == "write_not_allowed"
        assert tr.write_log == []
        assert c.get("/api/v1/capabilities", headers=auth(gw)).json()["writes_enabled"] is False


def test_verified_write_is_read_back_and_audited(app_env, tmp_path):
    app, gw, tr, memory = app_env(writes=True)
    with TestClient(app) as c:
        ready(c, gw)
        r = c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_normal": 21}, headers=auth(gw))
        assert r.status_code == 200, r.text
        res = r.json()["results"][0]
        assert res["confirmed"] == 21 and res["verified"] is True and res["previous"] == 22
        assert tr.write_log == [(0x3306, bytes([21]))]
        assert memory[0x3306] == bytes([21])
    audit = (tmp_path / "audit.log").read_text()
    assert "WRITE room_setpoint_normal_m2: 22 -> 21" in audit and "CONFIRMED" in audit


def test_invalid_values_and_unreleased_datapoints_are_rejected(app_env):
    app, gw, tr, _ = app_env(writes=True)
    with TestClient(app) as c:
        ready(c, gw)
        h = auth(gw)
        assert c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_normal": 99}, headers=h).status_code == 422
        assert c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_normal": 20.5}, headers=h).status_code == 422
        assert c.patch("/api/v1/heating-circuits/m2", json={"operating_mode": 9}, headers=h).status_code == 422
        # dhw_setpoint is not verified in the profile -> never written
        assert c.patch("/api/v1/hot-water", json={"setpoint": 50}, headers=h).status_code == 403
        assert c.patch("/api/v1/heating-circuits/nope", json={"room_setpoint_normal": 20}, headers=h).status_code == 404
        assert tr.write_log == []


def test_readback_mismatch_is_reported_as_failure(app_env):
    app, gw, tr, memory = app_env(writes=True)
    tr._memory_src = lambda: dict(build_demo_memory(0.0))      # device "forgets" writes
    with TestClient(app) as c:
        ready(c, gw)
        r = c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_normal": 21}, headers=auth(gw))
        assert r.status_code == 502 and r.json()["detail"]["code"] == "readback_mismatch"


def test_write_is_rejected_while_the_link_is_down(app_env):
    app, gw, tr, _ = app_env(writes=True)
    with TestClient(app) as c:
        ready(c, gw)
        tr.unplug()
        wait_for(lambda: not gw.client.connected)
        r = c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_normal": 21}, headers=auth(gw))
        assert r.status_code == 403
        assert tr.write_log == []


def test_values_become_invalid_when_the_link_drops_and_recover(app_env):
    app, gw, tr, _ = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        h = auth(gw)
        tr.unplug()
        wait_for(lambda: c.get("/api/v1/health").json()["optolink_connected"] is False)
        v = c.get("/api/v1/values", headers=h).json()["outside_temp"]
        assert v["valid"] is False and v["available"] is True        # kept, but flagged
        tr.replug()
        wait_for(lambda: c.get("/api/v1/values", headers=h).json()["outside_temp"]["valid"])
        assert c.get("/api/v1/health").json()["optolink_connected"] is True


def test_unknown_device_is_not_polled(app_env, tmp_path):
    app, gw, tr, memory = app_env()
    memory[0x00F8] = bytes([0x20, 0x99, 0, 0])
    with TestClient(app) as c:
        wait_for(lambda: gw.phase == "unsupported_device")
        assert c.get("/api/v1/values", headers=auth(gw)).status_code == 503
        assert c.get("/api/v1/status", headers=auth(gw)).json()["phase"] == "unsupported_device"


def test_websocket_auth_snapshot_and_events(app_env):
    app, gw, tr, memory = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        with c.websocket_connect("/api/v1/ws") as ws:
            ws.send_json({"type": "auth", "token": gw.token})
            snap = ws.receive_json()
            assert snap["type"] == "snapshot" and snap["values"]["outside_temp"]["value"] == 3.5
            memory[0x5525] = (80).to_bytes(2, "little")             # 8.0 degC
            for _ in range(40):
                msg = ws.receive_json()
                if msg.get("type") == "value_changed" and msg["name"] == "outside_temp":
                    assert msg["value"] == 8.0
                    break
            else:
                pytest.fail("no value_changed event")
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/api/v1/ws") as ws:
                ws.send_json({"type": "auth", "token": "wrong"})
                ws.receive_json()


def test_dashboard_is_served(app_env):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        r = c.get("/")
        assert r.status_code == 200 and "Heizung" in r.text
        assert c.get("/app.js").status_code == 200 and c.get("/fonts/archivo-var.woff2").status_code == 200
        assert "no-cache" in r.headers["cache-control"]


def test_token_can_be_replaced_and_old_one_stops_working(app_env, tmp_path):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        old = gw.token
        r = c.post("/api/v1/token", json={}, headers=auth(gw))
        assert r.status_code == 200 and r.json()["token"] and r.json()["token"] != old
        new = r.json()["token"]
        assert c.get("/api/v1/values", headers={"Authorization": f"Bearer {old}"}).status_code == 401
        assert c.get("/api/v1/values", headers={"Authorization": f"Bearer {new}"}).status_code == 200
        f = tmp_path / "token"
        assert f.read_text().strip() == new and (f.stat().st_mode & 0o777) == 0o600


def test_own_token_is_validated_and_not_echoed(app_env):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        for bad in ("short", "has space in it 1234567890", "umlaut-ä-1234567890123", "x" * 200):
            assert c.post("/api/v1/token", json={"new_token": bad}, headers=auth(gw)).status_code == 422
        good = "my-own-token-0123456789"
        r = c.post("/api/v1/token", json={"new_token": good}, headers=auth(gw))
        assert r.status_code == 200 and r.json()["token"] is None and gw.token == good
        assert c.post("/api/v1/token", json={}).status_code == 401


def test_token_change_logs_out_websockets(app_env):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        ready(c, gw)
        with c.websocket_connect("/api/v1/ws") as ws:
            ws.send_json({"type": "auth", "token": gw.token})
            assert ws.receive_json()["type"] == "snapshot"
            c.post("/api/v1/token", json={}, headers=auth(gw))
            with pytest.raises(WebSocketDisconnect) as exc:
                for _ in range(40):
                    ws.receive_json()
            assert exc.value.code == 4401


def test_token_change_is_refused_without_authentication(app_env):
    app, gw, *_ = app_env(auth=False)
    with TestClient(app) as c:
        wait_for(lambda: gw.phase == "running")
        assert c.post("/api/v1/token", json={}).status_code == 409


def test_test_release_allows_exactly_the_named_datapoint(tmp_path, profile):
    import yaml
    from pathlib import Path
    src = yaml.safe_load((Path(__file__).resolve().parents[1] / "profiles" / "20c8-vplusho1.yaml").read_text(encoding="utf-8"))
    for dp in src["datapoints"]:
        if dp.get("write"):
            dp["write"]["verified"] = False                                                  # nothing verified
    d = tmp_path / "profiles"
    d.mkdir()
    (d / "p.yaml").write_text(yaml.safe_dump(src, allow_unicode=True), encoding="utf-8")
    s = make_settings(tmp_path, d, writes=True)
    s.writes.test_release = ["room_setpoint_normal_m2"]
    tr = MockTransport(build_demo_memory(0.0))
    gw = Gateway(s, transport_factory=lambda: tr)
    app = create_app(s, gateway=gw)
    with TestClient(app) as c:
        ready(c, gw)
        h = auth(gw)
        assert c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_normal": 22}, headers=h).status_code == 200
        assert c.patch("/api/v1/heating-circuits/m2", json={"room_setpoint_reduced": 5}, headers=h).status_code == 403
        assert c.patch("/api/v1/hot-water", json={"setpoint": 50}, headers=h).status_code == 403
        assert [a for a, _ in tr.write_log] == [0x3306]


def test_test_release_with_unknown_name_stops_the_device_start(tmp_path, profiles_dir):
    s = make_settings(tmp_path, profiles_dir, writes=True)
    s.writes.test_release = ["no_such_datapoint"]
    tr = MockTransport(build_demo_memory(0.0))
    gw = Gateway(s, transport_factory=lambda: tr)
    with TestClient(create_app(s, gateway=gw)) as c:
        wait_for(lambda: gw.phase != "starting", 6)
        assert gw.heating is None and tr.write_log == []


def test_schedules_are_read_and_exposed(app_env):
    app, gw, *_ = app_env()
    with TestClient(app) as c:
        wait_for(lambda: gw.heating and c.get("/api/v1/schedules", headers=auth(gw)).json().get("hot_water", {}).get("days", {}).get("mo", {}).get("slots") is not None)
        s = c.get("/api/v1/schedules", headers=auth(gw)).json()
        assert s["m2_heating"]["days"]["mo"]["slots"] == [{"on": "15:30", "off": "22:00"}]
        assert s["hot_water"]["days"]["so"]["slots"] == [{"on": "02:30", "off": "08:00"}]
        assert s["m2_heating"]["uniform"] is True and s["circulation"]["status"] == "tested_doubtful"


def test_schedule_write_is_gated_validated_and_read_back(app_env):
    app, gw, *_ = app_env(writes=True)
    slot = {"slots": [{"on": "03:00", "off": "09:00"}]}
    with TestClient(app) as c:
        h = auth(gw)
        wait_for(lambda: c.get("/api/v1/schedules", headers=h).json().get("hot_water", {}).get("days", {}).get("mi", {}).get("slots") is not None)
        # not released in the profile -> rejected even with writes enabled
        assert c.put("/api/v1/schedules/m2_heating/mi", json=slot, headers=h).status_code == 403
        assert c.put("/api/v1/schedules/hot_water/mi", json={"slots": [{"on": "03:05", "off": "09:00"}]}, headers=h).status_code == 422
        r = c.put("/api/v1/schedules/hot_water/mi", json=slot, headers=h)
        assert r.status_code == 200, r.text
        res = r.json()["results"][0]
        assert res["verified"] is True and res["confirmed"] == slot["slots"] and res["previous"] == [{"on": "02:30", "off": "08:00"}]
        days = c.get("/api/v1/schedules", headers=h).json()["hot_water"]["days"]
        assert days["mi"]["slots"] == slot["slots"] and days["di"]["slots"] == [{"on": "02:30", "off": "08:00"}]
        assert c.put("/api/v1/schedules/nope/mi", json=slot, headers=h).status_code == 404
        assert c.put("/api/v1/schedules/hot_water/xx", json=slot, headers=h).status_code == 422


def test_party_and_holiday_are_written_in_a_safe_order(app_env):
    from datetime import date, timedelta
    app, gw, tr, memory = app_env(writes=True)
    a, b = date.today() + timedelta(days=10), date.today() + timedelta(days=12)
    with TestClient(app) as c:
        h = auth(gw)
        wait_for(lambda: c.get("/api/v1/holiday", headers=h).json().get("m2", {}).get("known"))
        assert c.get("/api/v1/holiday", headers=h).json()["m2"]["set"] is False
        r = c.patch("/api/v1/heating-circuits/m2", json={"party": 1}, headers=h)
        assert r.status_code == 200 and r.json()["results"][0]["confirmed"] == 1
        assert c.patch("/api/v1/heating-circuits/m2", json={"party": 2}, headers=h).status_code == 422
        assert c.patch("/api/v1/heating-circuits/m2", json={"economy": 1}, headers=h).status_code == 403   # not released
        # validation
        assert c.put("/api/v1/holiday/m2", json={"start": str(date.today() - timedelta(days=1)), "end": str(b)}, headers=h).status_code == 422
        assert c.put("/api/v1/holiday/m2", json={"start": str(b), "end": str(a)}, headers=h).status_code == 422
        assert c.put("/api/v1/holiday/m2", json={"start": "20.12.2026", "end": str(b)}, headers=h).status_code == 422
        assert c.put("/api/v1/holiday/m2", json={"start": str(a)}, headers=h).status_code == 422
        assert c.put("/api/v1/holiday/m2", json={"clear": True, "start": str(a)}, headers=h).status_code == 422
        # set, then clear
        r = c.put("/api/v1/holiday/m2", json={"start": str(a), "end": str(b)}, headers=h)
        assert r.status_code == 200, r.text
        assert [x["name"] for x in r.json()["results"]] == ["holiday_start_m2", "holiday_end_m2"]
        got = c.get("/api/v1/holiday", headers=h).json()["m2"]
        assert got["set"] and got["start"] == str(a) and got["end"] == str(b)
        r = c.put("/api/v1/holiday/m2", json={"clear": True}, headers=h)
        assert r.status_code == 200 and [x["name"] for x in r.json()["results"]] == ["holiday_end_m2", "holiday_start_m2"]
        assert c.get("/api/v1/holiday", headers=h).json()["m2"]["set"] is False


def test_state_changes_are_journaled(app_env):
    import logging
    app, gw, *_ = app_env()
    lines = []
    handler = logging.Handler()
    handler.emit = lambda r: lines.append(r.getMessage())
    with TestClient(app) as c:
        wait_for(lambda: c.get("/api/v1/health").json().get("optolink_connected"))
        logging.getLogger("journal").addHandler(handler)
        try:
            wait_for(lambda: gw.heating.cache.entry("heating_pump_m2").ok)
            dp = gw.heating.profile.by_name()["heating_pump_m2"]
            current = gw.heating.cache.entry("heating_pump_m2").value
            gw.heating.on_reading(dp, not current, bytes([int(not current)]))
            assert any(l.startswith("heating_pump_m2: ") and f"-> {not current}" in l for l in lines), lines
            mode = gw.heating.profile.by_name()["operating_mode_m2"]
            gw.heating.on_reading(mode, 1, b"\x01")
            assert any("operating_mode_m2" in l and "Nur Warmwasser" in l for l in lines), lines
        finally:
            logging.getLogger("journal").removeHandler(handler)
