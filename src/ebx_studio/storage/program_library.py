"""Programs saved by the user."""

from dataclasses import dataclass, replace
from pathlib import Path

from ebx_studio.core.program import Program
from ebx_studio.storage import json_codec, json_files


@json_codec.register
@dataclass(frozen=True)
class NamedProgram:
    name: str
    program: Program
    cell_name: str = ""


class ProgramLibrary:
    def __init__(self, path: Path) -> None:
        self._path = path
        saved = json_files.read(path) if path.exists() else ()
        self._programs: dict[str, NamedProgram] = {item.name: item for item in saved}

    @property
    def names(self) -> list[str]:
        return sorted(self._programs, key=str.casefold)

    def get(self, name: str) -> Program:
        return self._programs[name].program

    def cell_of(self, name: str) -> str:
        """The kind of cell it was written for; empty in older files."""
        return self._programs[name].cell_name

    def save(self, name: str, program: Program, cell_name: str = "") -> None:
        self._write({**self._programs, name: NamedProgram(name, program, cell_name)})

    def delete(self, name: str) -> None:
        self._write({k: v for k, v in self._programs.items() if k != name})

    def rename(self, old: str, new: str) -> None:
        item = replace(self._programs[old], name=new)
        self._write({**{k: v for k, v in self._programs.items() if k != old}, new: item})

    def _write(self, programs: dict[str, NamedProgram]) -> None:
        json_files.write(self._path, tuple(programs.values()))
        self._programs = programs
