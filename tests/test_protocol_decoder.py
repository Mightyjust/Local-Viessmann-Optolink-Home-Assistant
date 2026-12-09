import pytest

from app.devices.profile import Datapoint
from app.optolink import protocol as p
from app.optolink.decoder import decode, encode, in_range
from app.optolink.exceptions import DeviceError, ProtocolError, ValidationError


def dp(**kw):
    base = dict(name="x", label="x", addr=0x1000, length=2, type="int16", group="g", scale=0.1)
    base.update(kw)
    return Datapoint(**base)


def test_read_request_matches_frame_captured_from_the_heating():
    assert p.build_read_request(0x00F8, 2).hex(" ") == "41 05 00 01 00 f8 02 00"
    assert p.build_read_request(0x5525, 2).hex(" ") == "41 05 00 01 55 25 02 82"


def test_real_response_is_decoded():
    frame = bytes.fromhex("41 07 01 01 00 f8 02 20 c8 eb")
    r = p.decode_response(frame, func=p.FUNC_READ, addr=0x00F8, length=2)
    assert r.data == bytes([0x20, 0xC8])


def test_bad_checksum_length_and_address_are_rejected():
    good = bytes.fromhex("41 07 01 01 00 f8 02 20 c8 eb")
    with pytest.raises(ProtocolError):
        p.decode_response(good[:-1] + b"\x00", func=1, addr=0xF8, length=2)
    with pytest.raises(ProtocolError):
        p.decode_response(good[:-2], func=1, addr=0xF8, length=2)
    with pytest.raises(ProtocolError):
        p.decode_response(good, func=1, addr=0x0802, length=2)


def test_error_telegram_raises_device_error():
    body = bytes([5, p.MSG_ERROR, 1, 0x12, 0x34, 2])
    frame = bytes([p.START]) + body + bytes([p.checksum(body)])
    with pytest.raises(DeviceError):
        p.decode_response(frame, func=1, addr=0x1234, length=2)


@pytest.mark.parametrize("raw,expected", [
    ("c102", 70.5),      # boiler temperature seen on the heating
    ("f9ff", -0.7),      # negative outside temperature (signed)
    ("0400", 0.4),
])
def test_temperature_decoding(raw, expected):
    assert decode(dp(), bytes.fromhex(raw)) == expected


def test_counters_clock_bool_and_hex():
    assert decode(dp(type="uint32", length=4, scale=1), bytes.fromhex("76ef3e01")) == 20901750
    assert decode(dp(type="clock", length=8), bytes.fromhex("2026120903191237")) == "2026-12-09T19:12:37"
    assert decode(dp(type="bool", length=1), b"\x01") is True
    assert decode(dp(type="hex", length=2), bytes([0x20, 0xC8])) == "20C8"
    with pytest.raises(ProtocolError):
        decode(dp(type="clock", length=8), bytes.fromhex("2026139903191237"))   # month 13
    with pytest.raises(ProtocolError):
        decode(dp(), b"\x00")                                                     # wrong length


def test_range_validation():
    d = dp(range=(-50, 60))
    assert in_range(d, 20.0) and not in_range(d, 200.0)
    assert in_range(dp(type="bool", length=1), True)


def test_encode_enforces_limits_and_step():
    w = dict(write={"verified": True, "min": 10, "max": 30, "step": 1}, type="uint8", length=1, scale=1)
    assert encode(dp(**w), 22) == b"\x16"
    with pytest.raises(ValidationError):
        encode(dp(**w), 31)
    with pytest.raises(ValidationError):
        encode(dp(**w), 22.5)
    with pytest.raises(ValidationError):
        encode(dp(type="uint8", length=1, scale=1), 22)          # no write definition
    slope = dp(type="uint8", length=1, scale=0.1, write={"verified": True, "min": 0.2, "max": 3.5, "step": 0.1})
    assert encode(slope, 1.4) == b"\x0e"


def test_schedule_decoding_matches_the_display_of_the_real_heating():
    from app.optolink.decoder import decode_schedule
    # heating M2 (display: slot 1 empty, slot 2 15:30-22:00) and hot water (slot 1 02:30-08:00)
    assert decode_schedule(bytes.fromhex("ffff7bb0ffffffff")) == [{"on": "15:30", "off": "22:00"}]
    assert decode_schedule(bytes.fromhex("1340ffffffffffff")) == [{"on": "02:30", "off": "08:00"}]
    assert decode_schedule(b"\xff" * 8) == []
    assert len(decode_schedule(bytes.fromhex("1340 7bb0 ffff ffff".replace(" ", "")))) == 2


@pytest.mark.parametrize("raw", ["13ffffffffffffff", "ffff3fb0ffffffff", "ffffc1b0ffffffff"])
def test_corrupt_schedule_is_rejected(raw):
    from app.optolink.decoder import decode_schedule
    with pytest.raises(ProtocolError):
        decode_schedule(bytes.fromhex(raw))


def test_schedule_encoding_roundtrip_and_validation():
    from app.optolink.decoder import decode_schedule, encode_schedule
    from app.optolink.exceptions import ValidationError
    slots = [{"on": "02:30", "off": "08:00"}, {"on": "15:30", "off": "22:00"}]
    assert encode_schedule([{"on": "02:30", "off": "08:00"}]) == bytes.fromhex("1340ffffffffffff")
    assert decode_schedule(encode_schedule(slots)) == slots
    assert encode_schedule([]) == b"\xff" * 8
    assert encode_schedule([{"on": "00:00", "off": "24:00"}]) == bytes([0, 24 * 8]) + b"\xff" * 6
    bad = [
        [{"on": "02:35", "off": "08:00"}],                       # not a 10-minute step
        [{"on": "08:00", "off": "02:30"}],                       # off before on
        [{"on": "02:00", "off": "08:00"}, {"on": "07:00", "off": "09:00"}],   # overlap
        [{"on": "01:00", "off": "02:00"}] * 5,                   # too many slots
        [{"on": "25:00", "off": "26:00"}],
        [{"on": "1:00", "off": "2:00"}],
        [{"on": "01:00"}],
        "02:30-08:00",
    ]
    for b in bad:
        with pytest.raises(ValidationError):
            encode_schedule(b)


def test_date_roundtrip_matches_controller_format():
    from app.devices.profile import Datapoint
    from app.optolink.decoder import HOLIDAY_UNSET, decode, encode
    from app.optolink.exceptions import ValidationError
    dp = Datapoint(name="h", label="h", addr=0x3309, length=8, type="date", group="g", write={"verified": True})
    assert decode(dp, bytes.fromhex("1970010104000000")) == "1970-01-01"
    assert encode(dp, HOLIDAY_UNSET).hex() == "1970010104000000"
    raw = encode(dp, "2026-12-20")
    assert raw.hex() == "2026122007000000" and decode(dp, raw) == "2026-12-20"
    for bad in ("2026-13-01", "20.12.2026", "1999-01-01", 5, None):
        with pytest.raises(ValidationError):
            encode(dp, bad)
