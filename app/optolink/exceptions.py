"""Exceptions of the Optolink layer."""


class OptolinkError(Exception):
    """Base class for all Optolink errors."""


class NotConnectedError(OptolinkError):
    """The serial port is not open or the device is in reconnect back-off."""


class TransportError(OptolinkError):
    """The serial port failed (unplugged, I/O error)."""


class OptolinkTimeout(OptolinkError):
    """The device did not answer in time."""


class ProtocolError(OptolinkError):
    """Malformed telegram (wrong start byte, length or checksum)."""


class DeviceError(OptolinkError):
    """The device answered with an error telegram or NACK (e.g. unknown address)."""


class WriteNotAllowed(OptolinkError):
    """A write was requested but writes are not enabled/verified."""


class ValidationError(OptolinkError):
    """A value or datapoint definition is not valid."""
