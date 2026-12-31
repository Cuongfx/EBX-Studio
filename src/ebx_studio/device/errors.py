"""Errors raised by the device layer."""


class DeviceError(Exception):
    """Base class for tester errors."""


class LinkError(DeviceError):
    """The serial link is closed, unplugged or silent."""


class ReplyTimeoutError(LinkError):
    """The tester did not send a complete reply in time."""


class FrameError(DeviceError):
    """A reply arrived but its contents are not valid."""


class CommandLimitError(DeviceError):
    """A command is outside what the tester model accepts."""


class ChannelNotIdleError(DeviceError):
    """A start was requested before the channel's output was seen to be off."""


class CommandRejectedError(DeviceError):
    """The tester answered but did not acknowledge the command."""
