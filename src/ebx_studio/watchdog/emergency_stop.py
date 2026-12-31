"""Stop every output of one tester, given only its port."""

import logging
import time
from collections.abc import Callable

from ebx_studio.device.client import TesterClient
from ebx_studio.device.errors import DeviceError
from ebx_studio.device.port import SerialTransport, Transport
from ebx_studio.device.profiles import PROFILES_BY_TYPE

# The tester stops by itself after about 30 s of silence, but attempts that
# reach it count as contact, so keep trying for longer than that.
GIVE_UP_S = 60.0
RETRY_S = 0.5

log = logging.getLogger(__name__)


def stop_tester(
    port: str,
    open_transport: Callable[[str], Transport] = SerialTransport,
    give_up_s: float = GIVE_UP_S,
) -> bool:
    """True once every output was read as off."""
    deadline = time.monotonic() + give_up_s
    while time.monotonic() < deadline:
        try:
            transport = open_transport(port)
        except DeviceError as error:
            # Closed app not gone yet, cable out, or a new app already has it.
            log.warning("%s: cannot open: %s", port, error)
            time.sleep(RETRY_S)
            continue
        try:
            if _stop_until_off(transport, deadline):
                log.info("%s: all outputs off", port)
                return True
        except DeviceError as error:
            log.warning("%s: %s", port, error)
        finally:
            transport.close()
        time.sleep(RETRY_S)
    log.error("%s: gave up without confirming that the outputs are off", port)
    return False


def _stop_until_off(transport: Transport, deadline: float) -> bool:
    # Any known profile can identify; the reply says which one to use.
    profile = next(iter(PROFILES_BY_TYPE.values()))
    identity = TesterClient(transport, profile).identify()
    if identity.type_code not in PROFILES_BY_TYPE:
        log.error("not a known tester: 0x%02X", identity.type_code)
        return False
    client = TesterClient(transport, PROFILES_BY_TYPE[identity.type_code])
    while time.monotonic() < deadline:
        failures = client.stop_all()
        if failures:
            log.warning("some stops failed: %s", failures)
        if all(reading.output_off for reading in client.poll()):
            return True
        time.sleep(RETRY_S)
    return False
