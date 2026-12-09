import json

from app.services.cache_service import History, ValueCache
from app.services.consumption_service import ConsumptionService


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_stale_values_are_flagged_not_hidden(profile):
    clk = Clock()
    cache = ValueCache(profile, clock=clk)
    v = cache.view("outside_temp")
    assert not v["available"] and v["value"] is None
    cache.update("outside_temp", 3.5, b"\x23\x00")
    assert cache.view("outside_temp")["stale"] is False
    clk.t += 20 * 3 + 1                                     # > 3 x poll interval (20 s)
    v = cache.view("outside_temp")
    assert v["stale"] is True and v["value"] == 3.5 and v["available"]
    cache.fail("outside_temp", "timeout")
    assert cache.view("outside_temp")["valid"] is False and cache.view("outside_temp")["error"] == "timeout"


def test_startup_only_values_never_go_stale(profile):
    clk = Clock()
    cache = ValueCache(profile, clock=clk)
    cache.update("device_id", "20C8", b"\x20\xc8")
    clk.t += 10_000
    assert cache.view("device_id")["stale"] is False


def test_enum_label_and_verification_flag(profile):
    cache = ValueCache(profile)
    cache.update("operating_mode_m2", 2, b"\x02")
    v = cache.view("operating_mode_m2")
    assert v["value_label"] == "Heizen und Warmwasser" and v["label_verified"] is True   # confirmed at the display


def test_history_keeps_changes_and_limits_size():
    h = History(sample_interval_s=60, retention_h=1)
    for i in range(500):
        h.record("t", float(i), now=1000.0 + i * 61)
    assert len(h.series("t")) == 60                          # bounded ring buffer


# ---------------------------------------------------------------- consumption
def make(tmp_path, clk, **kw):
    return ConsumptionService(tmp_path / "c.json", oil_flow_l_per_h=kw.pop("flow", 2.5), clock=clk, **kw)


def test_first_reading_is_only_a_baseline(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk)
    c.on_runtime(20_000_000)
    assert c.snapshot()["total"]["runtime_s"] == 0


def test_delta_is_accumulated_and_converted(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk)
    c.on_runtime(1000)
    clk.t += 3600
    c.on_runtime(1000 + 1800)                                 # burner ran 30 min
    s = c.snapshot()["total"]
    assert s["runtime_s"] == 1800 and s["liters"] == 1.25 and s["kwh"] == 12.5


def test_no_litres_without_configured_flow(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk, flow=None)
    c.on_runtime(0); clk.t += 100; c.on_runtime(60)
    snap = c.snapshot()
    assert snap["total"]["runtime_s"] == 60 and snap["total"]["liters"] is None and not snap["configured"]


def test_counter_reset_never_gives_negative_values(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk)
    c.on_runtime(5000); clk.t += 60; c.on_runtime(5030)
    clk.t += 60; c.on_runtime(10)                             # controller counter was reset
    clk.t += 60; c.on_runtime(40)
    s = c.snapshot()
    assert s["total"]["runtime_s"] == 30 + 30 and s["counter_resets"] == 1


def test_32bit_overflow_is_handled(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk)
    c.on_runtime(2**32 - 10); clk.t += 60; c.on_runtime(20)
    assert c.snapshot()["total"]["runtime_s"] == 30 and c.snapshot()["counter_resets"] == 0


def test_implausible_jump_is_ignored(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk)
    c.on_runtime(0); clk.t += 10; c.on_runtime(100_000)       # 100000 s in 10 s is impossible
    assert c.snapshot()["total"]["runtime_s"] == 0 and c.snapshot()["ignored_anomalies"] == 1


def test_outage_is_caught_up_without_double_counting(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk)
    c.on_runtime(1000); clk.t += 10
    c.on_runtime(1010)
    clk.t += 6 * 3600                                         # link/Pi down for 6 h, burner ran 2 h
    c.on_runtime(1010 + 7200)
    c.on_runtime(1010 + 7200)                                 # same reading again: no extra delta
    assert c.snapshot()["total"]["runtime_s"] == 10 + 7200


def test_state_survives_restart(tmp_path):
    clk = Clock()
    c = make(tmp_path, clk, persist_interval_s=0)
    c.on_runtime(100); clk.t += 100; c.on_runtime(160); c.on_starts(7); clk.t += 100; c.on_starts(9)
    c.persist(force=True)
    assert json.loads((tmp_path / "c.json").read_text())["version"] == 1
    clk.t += 100
    c2 = make(tmp_path, clk)
    c2.on_runtime(200)                                        # continues from the stored baseline
    assert c2.snapshot()["total"]["runtime_s"] == 100 and c2.snapshot()["total"]["starts"] == 2


def test_corrupt_state_file_does_not_crash(tmp_path):
    (tmp_path / "c.json").write_text("{not json")
    c = make(tmp_path, Clock())
    assert c.snapshot()["total"]["runtime_s"] == 0
