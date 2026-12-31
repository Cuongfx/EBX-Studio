"""The right-click menu of several selected channels."""

from collections.abc import Callable

from PySide6.QtWidgets import QMenu, QWidget

from ebx_studio.ui.channel_actions import ChannelActions, Key
from ebx_studio.ui.context import Context


def group_menu(
    context: Context,
    actions: ChannelActions,
    keys: list[Key],
    clear_selection: Callable[[], None],
    parent: QWidget,
) -> QMenu:
    """Each entry says how many of the channels it is for."""
    t = context.texts
    menu = QMenu(parent)
    menu.aboutToHide.connect(menu.deleteLater)

    def add(text: str, count: int, do: Callable[[], object]) -> None:
        menu.addAction(f"{text} ({count})", do).setEnabled(count > 0)

    title = menu.addAction(t("group.title", n=len(keys)))
    title.setEnabled(False)
    bold = title.font()
    bold.setBold(True)
    title.setFont(bold)
    menu.addSeparator()
    idle = [key for key in keys if actions.idle(*key)]
    assigned = [key for key in idle if context.assignments.get(*key)]
    add(t("assign"), len(idle), lambda: actions.assign_requested.emit(idle))
    add(t("unassign.none"), len(assigned), lambda: actions.unassign_many(assigned))
    menu.addSeparator()
    ready = actions.ready_to_start(keys)
    add(t("group.start"), len(ready), lambda: actions.ask_start(ready))
    menu.addSeparator()
    for name in ("pause", "resume", "skip", "stop"):
        able = [key for key in keys if name in actions.available(*key)]
        add(t(name), len(able), lambda name=name, able=able: actions.perform_many(name, able))
    menu.addSeparator()
    menu.addAction(t("group.clear"), clear_selection)
    return menu
