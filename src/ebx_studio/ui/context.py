"""What every page needs, handed over instead of being global."""

from dataclasses import dataclass, field
from pathlib import Path

from ebx_studio.app.session import Session
from ebx_studio.core.models import HardwareLimits
from ebx_studio.core.program import Program
from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.storage.assignments import AssignmentStore
from ebx_studio.storage.draft_file import DraftFile
from ebx_studio.storage.program_library import ProgramLibrary
from ebx_studio.storage.run_repository import SavedRun
from ebx_studio.storage.settings import SettingsStore
from ebx_studio.ui.background import Background
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.live_store import LiveStore
from ebx_studio.ui.program.undo import UndoStack
from ebx_studio.ui.theme import Palette


@dataclass
class Draft:
    """The program being written; survives a change of language or theme."""

    name: str = ""
    program: Program = Program(())
    saved: bool = True
    cell_name: str = ""
    opened_as: str = ""  # its name in the library, so that saving may replace it
    chart_hidden: bool = False
    undo: UndoStack = field(default_factory=UndoStack)

    @property
    def unsaved(self) -> bool:
        return not self.saved and bool(self.program.steps)


@dataclass
class Context:
    session: Session
    store: LiveStore
    background: Background
    settings: SettingsStore
    library: ProgramLibrary
    assignments: AssignmentStore
    draft_file: DraftFile
    database: Path
    texts: Texts
    palette: Palette
    restored: dict[tuple[str, int], SavedRun]  # loaded after a crash, not resumed yet
    # Channels with a run that was cut short and could still be restored.
    interrupted: set[tuple[str, int]] = field(default_factory=set)
    draft: Draft = field(default_factory=Draft)
    hardware: HardwareLimits = EBC_X0510A.hardware_limits  # the only model supported so far
