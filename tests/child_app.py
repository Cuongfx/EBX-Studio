"""An app without a UI, run as its own process so that tests can kill it."""

import sys
import time
from pathlib import Path

from loop_bench import LIMITS
from test_runner import discharge

from ebx_studio.app.session import Session, TesterConfig
from ebx_studio.core.program import Program
from ebx_studio.device.profiles import EBC_X0510A

if __name__ == "__main__":
    folder, url, behaviour = sys.argv[1:]
    config = TesterConfig("T1", url, EBC_X0510A)
    session = Session(Path(folder), [config], lambda name, event: None, print)
    session.start_run("T1", 0, "test", Program((discharge(1.0, 3600),)), LIMITS)
    print("started", flush=True)
    if behaviour == "hang":
        time.sleep(3)
        session.request("T1", lambda loop: time.sleep(1000))
    time.sleep(1000)
