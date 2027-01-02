"""The trace that a crash outside Python leaves."""

import os
import subprocess
import sys
from pathlib import Path

from ebx_studio.app import crash_log

CRASH = (
    "import faulthandler, sys; from pathlib import Path;"
    "from ebx_studio.app.crash_log import record_crashes;"
    "record_crashes(Path(sys.argv[1])); faulthandler._sigsegv()"
)


def crash(folder):
    source = str(Path(crash_log.__file__).parents[2])
    command = [sys.executable, "-c", CRASH, str(folder)]
    return subprocess.run(command, check=False, env=os.environ | {"PYTHONPATH": source}).returncode


def test_a_crash_is_written_down_and_earlier_ones_are_kept(tmp_path):
    assert crash(tmp_path) != 0
    assert crash(tmp_path) != 0
    text = (tmp_path / crash_log.NAME).read_text("utf-8")
    assert text.count("--- started") == 2
    assert text.count("most recent call first") >= 2


def test_the_file_does_not_grow_for_ever(tmp_path):
    (tmp_path / crash_log.NAME).write_text("x" * (crash_log.MOST_BYTES + 1), "utf-8")
    crash(tmp_path)
    text = (tmp_path / crash_log.NAME).read_text("utf-8")
    assert len(text) < 20_000 and "most recent call first" in text
