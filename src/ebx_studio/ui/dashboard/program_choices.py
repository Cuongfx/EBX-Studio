"""Which version of a program a channel gets. What is on the screen but not yet
saved is offered too, and says so."""

from dataclasses import dataclass, replace

from ebx_studio.core.program import Program
from ebx_studio.storage.assignments import Assignment
from ebx_studio.ui.context import Context


@dataclass(frozen=True)
class Offer:
    label: str
    name: str
    program: Program
    cell_name: str


def offers(context: Context, existing: Assignment | None) -> list[Offer]:
    """The program of the channel first, then the unsaved one, then the library."""
    found: list[Offer] = []
    if draft := _unsaved(context):
        name = context.texts("run.unsaved", name=draft[0])
        found.append(Offer(name, *draft, context.draft.cell_name))
    library = context.library
    found += [Offer(name, name, library.get(name), library.cell_of(name)) for name in library.names]
    if existing and not any(offer.name == existing.name for offer in found):
        found.append(Offer(existing.name, existing.name, existing.program, existing.cell_name))
    return sorted(found, key=lambda offer: existing is None or offer.name != existing.name)


def newer_version(context: Context, item: Assignment) -> Assignment | None:
    """With the program as it is now, if it was edited after it was set."""
    draft, library = _unsaved(context), context.library
    if draft and draft[0] == item.name:
        program = draft[1]
    elif item.name in library.names:
        program = library.get(item.name)
    else:
        return None
    if program.steps == item.program.steps:
        return None
    program = replace(program, cell_capacity_ah=item.program.cell_capacity_ah)
    return replace(item, program=program)


def _unsaved(context: Context) -> tuple[str, Program] | None:
    draft = context.draft
    if draft.saved or not draft.program.steps:
        return None
    return draft.name or context.texts("program.untitled"), draft.program
