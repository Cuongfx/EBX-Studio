"""Which tests of the tester are done and which one runs, for the live view to show.

Whoever carries out the tests writes it:
python -m ebx_studio.liveview.test_status --data FOLDER A3 running "Charge 0.5 A, 20 s"
"""

import argparse
import json
from dataclasses import asdict, dataclass, replace
from enum import Enum
from pathlib import Path

FILE_NAME = "tests.json"


class TestState(Enum):
    WAITING = "waiting"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"


@dataclass(frozen=True)
class TestLine:
    name: str
    state: TestState
    text: str = ""


def read(folder: Path) -> tuple[TestLine, ...]:
    try:
        content = json.loads((folder / FILE_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ()
    return tuple(TestLine(it["name"], TestState(it["state"]), it["text"]) for it in content)


def set_line(folder: Path, name: str, state: TestState, text: str | None = None) -> None:
    """Change one test, or add it at the end. Without a text the old one stays."""
    lines = list(read(folder))
    place = next((at for at, line in enumerate(lines) if line.name == name), len(lines))
    old = lines[place] if place < len(lines) else TestLine(name, state)
    lines[place : place + 1] = [replace(old, state=state, text=old.text if text is None else text)]
    content = [asdict(line) | {"state": line.state.value} for line in lines]
    draft = folder / f"{FILE_NAME}.tmp"
    draft.write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
    draft.replace(folder / FILE_NAME)


def main() -> None:
    parser = argparse.ArgumentParser(prog="ebx_studio.liveview.test_status")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("name")
    parser.add_argument("state", choices=[state.value for state in TestState])
    parser.add_argument("text", nargs="?")
    given = parser.parse_args()
    set_line(given.data, given.name, TestState(given.state), given.text)


if __name__ == "__main__":
    main()
