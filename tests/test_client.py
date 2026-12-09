import threading
import time

import pytest

from app.optolink.client import ClientConfig, OptolinkClient
from app.optolink.exceptions import (
    DeviceError,
    NotConnectedError,
    OptolinkTimeout,
    WriteNotAllowed,
)
from app.optolink.mock import MockTransport


def read(client, addr=0x5525, n=2):
    return client.submit_read(addr, n).result(timeout=5)


def test_read_value(client, memory):
    assert read(client) == memory[0x5525]
    assert client.connected and client.snapshot()["session_inits"] == 1


def test_dropped_frame_is_retried(client, transport, memory):
    transport.drop_next = 1
    assert read(client) == memory[0x5525]
    assert client.snapshot()["retries"] == 1 and client.snapshot()["timeouts"] == 1


def test_corrupt_checksum_is_retried(client, transport, memory):
    transport.corrupt_next = 1
    assert read(client) == memory[0x5525]
    assert client.snapshot()["protocol_errors"] == 1


def test_nack_is_a_device_error_without_disconnect(client, transport):
    transport.nack_next = 5
    with pytest.raises(DeviceError):
        read(client)
    transport.nack_next = 0
    assert client.connected


def test_unknown_address_does_not_break_the_link(client):
    with pytest.raises(DeviceError):
        read(client, 0x1234)
    assert client.connected
    assert read(client)  # still working


def test_gives_up_after_retries_and_reconnects(client, transport):
    transport.drop_next = 100
    with pytest.raises(OptolinkTimeout):
        read(client)
    assert client.snapshot()["timeouts"] == 3            # 1 try + 2 retries
    transport.drop_next = 0
    time.sleep(0.5)
    for _ in range(40):
        try:
            assert read(client)
            break
        except (NotConnectedError, OptolinkTimeout):
            time.sleep(0.1)
    else:
        pytest.fail("did not recover")


def test_unplug_and_replug_recovers_automatically(client, transport, memory):
    assert read(client)
    states = []
    client.add_state_listener(states.append)
    transport.unplug()
    with pytest.raises(NotConnectedError):
        read(client)
    assert not client.connected
    transport.replug()
    deadline = time.time() + 5
    while time.time() < deadline and not client.connected:
        time.sleep(0.1)                                    # idle housekeeping reconnects on its own
    assert client.connected
    assert read(client) == memory[0x5525]
    assert states == [False, True]


def test_backoff_prevents_a_reconnect_storm():
    class Broken(MockTransport):
        def open(self):
            self.opens = getattr(self, "opens", 0) + 1
            raise __import__("app.optolink.exceptions", fromlist=["x"]).TransportError("no device")

    tr = Broken({})
    c = OptolinkClient(lambda: tr, ClientConfig(reconnect_min_s=0.3, reconnect_max_s=0.6, pause_s=0))
    c.start()
    time.sleep(1.0)
    c.stop()
    assert 1 <= tr.opens <= 4                              # a handful, not hundreds


def test_writes_are_blocked_by_default(client, transport):
    with pytest.raises(WriteNotAllowed):
        client.submit_write(0x3306, b"\x15").result(timeout=2)
    assert transport.write_log == []


def test_requests_are_serialised_under_concurrency(client, memory):
    results, errors = [], []

    def worker(addr):
        try:
            results.append((addr, read(client, addr, len(memory[addr]))))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    addrs = [0x5525, 0x0810, 0x0886, 0x088A, 0x3900, 0x0812] * 8
    threads = [threading.Thread(target=worker, args=(a,)) for a in addrs]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and len(results) == len(addrs)
    assert all(data == memory[a] for a, data in results)    # no interleaved/mixed-up responses
