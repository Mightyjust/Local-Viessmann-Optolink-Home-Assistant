import asyncio
import socket

from app.core.config import Settings
from app.services import discovery
from app.services.discovery import SERVICE_TYPE, Discovery, gateway_id


class FakeAsyncZeroconf:
    instances = []

    def __init__(self, *a, **k):
        self.registered = []
        self.unregistered = []
        self.closed = False
        FakeAsyncZeroconf.instances.append(self)

    async def async_register_service(self, info):
        self.registered.append(info)

    async def async_unregister_service(self, info):
        self.unregistered.append(info)

    async def async_close(self):
        self.closed = True


def _settings(**over):
    base = {"optolink": {"transport": "serial"}, "server": {"host": "192.168.178.50", "port": 8080}}
    for k, v in over.items():
        base.setdefault(k, {}).update(v)
    return Settings.model_validate(base)


def _run(coro):
    return asyncio.run(coro)


def _patch(monkeypatch):
    FakeAsyncZeroconf.instances = []
    import zeroconf.asyncio as zca
    monkeypatch.setattr(zca, "AsyncZeroconf", FakeAsyncZeroconf)


def test_announces_address_port_and_version_but_no_secret(monkeypatch):
    _patch(monkeypatch)
    d = Discovery(_settings(), "9.9.9")
    _run(d.start())
    (zc,) = FakeAsyncZeroconf.instances
    (info,) = zc.registered
    assert info.type == SERVICE_TYPE and info.port == 8080
    assert info.addresses == [socket.inet_aton("192.168.178.50")]
    props = {k.decode() if isinstance(k, bytes) else k: (v.decode() if isinstance(v, bytes) else v) for k, v in info.properties.items()}
    assert props == {"id": gateway_id(), "version": "9.9.9", "api": "/api/v1"}
    assert "token" not in " ".join(props).lower()
    _run(d.stop())
    assert zc.unregistered and zc.closed


def test_gateway_id_is_stable_and_anonymous(monkeypatch):
    a, b = gateway_id(), gateway_id()
    assert a == b and len(a) == 12 and all(ch in "0123456789abcdef" for ch in a)
    try:
        raw = open("/etc/machine-id").read().strip()
        assert raw not in a
    except OSError:
        pass


def test_disabled_demo_and_loopback_are_not_announced(monkeypatch):
    _patch(monkeypatch)
    for s in (_settings(discovery={"enabled": False}),
              _settings(optolink={"transport": "mock"}),
              _settings(server={"host": "127.0.0.1"})):
        _run(Discovery(s, "1").start())
    assert FakeAsyncZeroconf.instances == []


def test_wildcard_host_announces_every_lan_address(monkeypatch):
    _patch(monkeypatch)
    monkeypatch.setattr(discovery, "local_ipv4", lambda: ["192.168.178.50", "10.0.0.7"])
    _run(Discovery(_settings(server={"host": "0.0.0.0"}), "1").start())
    (info,) = FakeAsyncZeroconf.instances[0].registered
    assert info.addresses == [socket.inet_aton("192.168.178.50"), socket.inet_aton("10.0.0.7")]


def test_failure_to_announce_never_raises(monkeypatch):
    class Broken(FakeAsyncZeroconf):
        async def async_register_service(self, info):
            raise OSError("no multicast")

    import zeroconf.asyncio as zca
    monkeypatch.setattr(zca, "AsyncZeroconf", Broken)
    d = Discovery(_settings(), "1")
    _run(d.start())          # must not raise
    _run(d.stop())


def test_local_ipv4_skips_loopback_and_link_local():
    for a in discovery.local_ipv4():
        assert not a.startswith("127.") and not a.startswith("169.254.")
