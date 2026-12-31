"""Delete and rename saved programs, everywhere they are in use."""

from dataclasses import replace

from PySide6.QtWidgets import QWidget

from ebx_studio.core.program import Program
from ebx_studio.ui.channel_actions import ChannelActions, Key
from ebx_studio.ui.context import Context
from ebx_studio.ui.widgets import ask

MAX_SHOWN_NAMES = 8


def ask_delete(
    parent: QWidget, context: Context, actions: ChannelActions, names: list[str]
) -> bool:
    """Also clears it from channels that wait to run it, or it would still be
    offered there. A run under way goes on, and data in the history stays."""
    t, waiting = context.texts, _waiting(context, actions, names)
    shown = [f"•  {name}" for name in names[:MAX_SHOWN_NAMES]]
    if len(names) > len(shown):
        shown.append(f"+{len(names) - len(shown)}")
    question = t("library.delete.ask", n=len(names), names="\n".join(shown))
    if waiting:
        question += "\n\n" + t("library.delete.channels", n=len(waiting))
    if not ask(parent, t, question, t("delete"), careful=True):
        return False
    for name in names:
        context.library.delete(name)
    actions.unassign_many(waiting)
    if context.draft.opened_as in names:
        if context.draft.unsaved:
            context.draft.opened_as = ""  # changes not saved anywhere else are kept
        else:
            empty_draft(context)
    return True


def rename(context: Context, actions: ChannelActions, old: str, new: str) -> None:
    waiting = _waiting(context, actions, [old])
    context.library.rename(old, new)
    items = [context.assignments.get(*key) for key in waiting]
    actions.assign([replace(item, name=new) for item in items])
    draft = context.draft
    if draft.opened_as == old:
        draft.opened_as = new
        if draft.name == old:
            draft.name = new


def empty_draft(context: Context) -> None:
    draft = context.draft
    draft.name, draft.opened_as, draft.saved = "", "", True
    draft.program = Program((), draft.program.cell_capacity_ah)
    draft.undo.clear()


def _waiting(context: Context, actions: ChannelActions, names: list[str]) -> list[Key]:
    return [
        key
        for tester in context.settings.current.testers
        for key in actions.assigned_on(tester.name)
        if actions.idle(*key) and context.assignments.get(*key).name in names
    ]
