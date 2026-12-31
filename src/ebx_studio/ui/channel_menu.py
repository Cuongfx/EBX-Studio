"""The right-click menu of a channel."""

from collections.abc import Callable
from functools import partial

from PySide6.QtWidgets import QMenu, QWidget

from ebx_studio.ui.channel_actions import ChannelActions
from ebx_studio.ui.context import Context


def channel_menu(
    context: Context, actions: ChannelActions, tester: str, channel: int, parent: QWidget
) -> QMenu:
    """Every entry is always there, greyed out when it makes no sense now, so
    that each keeps its place."""
    t = context.texts
    menu = QMenu(parent)
    menu.setToolTipsVisible(True)
    menu.aboutToHide.connect(menu.deleteLater)
    available = actions.available(tester, channel)
    idle = actions.idle(tester, channel)
    assigned = context.assignments.get(tester, channel)
    has_run = context.store.channel(tester, channel).run_id is not None

    def add(text: str, enabled: bool, do: Callable[[], object], tip: str = "") -> None:
        action = menu.addAction(text, do)
        action.setEnabled(enabled)
        action.setToolTip(tip)

    def add_run_action(name: str) -> None:
        do = partial(actions.perform, name, tester, channel)
        add(t(name), name in available, do, t(f"tip.{name}"))

    title = menu.addAction(t("channel", n=channel + 1))
    title.setEnabled(False)
    bold = title.font()
    bold.setBold(True)
    title.setFont(bold)
    menu.addSeparator()
    add(t("assign"), idle, lambda: actions.assign_requested.emit([(tester, channel)]))
    clear = t("unassign", name=assigned.name) if assigned else t("unassign.none")
    add(clear, idle and assigned is not None, lambda: actions.unassign(tester, channel))
    menu.addSeparator()
    add_run_action("start")
    ready = actions.ready_to_start(actions.assigned_on(tester))
    add(t("start_all", n=len(ready)), bool(ready), lambda: actions.ask_start(ready))
    menu.addSeparator()
    for name in ("pause", "resume", "edit_steps", "skip", "goto", "stop"):
        add_run_action(name)
    menu.addSeparator()
    add(t("detail"), True, lambda: actions.detail_requested.emit(tester, channel))
    add(t("history.export") + "…", has_run, lambda: actions.export(tester, channel))
    add(t("channel_history"), True, lambda: actions.history_requested.emit(tester, channel))
    return menu
