"""App settings: testers, cells, language, theme and sound."""

from dataclasses import dataclass, replace
from pathlib import Path

from ebx_studio.core.cell_catalog import CATALOG, CATALOG_VERSION, HAIDI, with_new_cells
from ebx_studio.core.cell_profile import CellProfile
from ebx_studio.storage import json_codec, json_files

DEFAULT_CELL = HAIDI


@json_codec.register
@dataclass(frozen=True)
class SavedTester:
    name: str
    port: str


@json_codec.register
@dataclass(frozen=True)
class Settings:
    language: str = "en"
    dark: bool = False
    sound: bool = True  # when a channel finishes or has a fault
    window: str = ""  # its size and place, as Qt writes them
    testers: tuple[SavedTester, ...] = ()
    cells: tuple[CellProfile, ...] = CATALOG
    catalog_version: int = 0  # of the cells added so far; a deleted one stays deleted


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        saved: Settings = json_files.read(path) if path.exists() else Settings()
        if saved.catalog_version < CATALOG_VERSION:
            cells = with_new_cells(saved.cells)
            saved = replace(saved, cells=cells, catalog_version=CATALOG_VERSION)
        self.current = saved

    def save(self, settings: Settings) -> None:
        json_files.write(self._path, settings)
        self.current = settings
