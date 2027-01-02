"""All testers and their channels at a glance."""

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QGridLayout, QMenu, QScrollArea, QVBoxLayout, QWidget

from ebx_studio.app.events import LinkState
from ebx_studio.ui.channel_actions import ChannelActions, Key
from ebx_studio.ui.channel_menu import channel_menu
from ebx_studio.ui.context import Context
from ebx_studio.ui.dashboard.channel_card import ChannelCard
from ebx_studio.ui.dashboard.selection_area import SelectionArea
from ebx_studio.ui.group_menu import group_menu
from ebx_studio.ui.widgets import button, clear, label, panel, row

COLUMNS = 4
CHANNELS = 8


class DashboardPage(QWidget):
    channel_opened = Signal(str, int)
    add_tester_requested = Signal()
    add_demo_requested = Signal()
    restore_requested = Signal()
    found_accepted = Signal()

    def __init__(self, context: Context, actions: ChannelActions) -> None:
        super().__init__()
        self.setObjectName("page")
        self._context = context
        self._actions = actions
        self._cards: dict[Key, ChannelCard] = {}
        self._selected: set[Key] = set()
        self._links: dict[str, QWidget] = {}
        t = context.texts
        self._banner_text = label()
        self._banner = panel(
            row(
                self._banner_text,
                None,
                button(t("interrupted.open"), self.restore_requested.emit),
            )
        )
        self._banner.setObjectName("banner")
        self._banner.hide()
        self._found_text = label()
        self._found = panel(
            row(
                self._found_text,
                None,
                button(t("found.use"), self.found_accepted.emit, "primary", t("tester.warning")),
            )
        )
        self._found.setObjectName("banner")
        self._found.hide()
        self._area = content = SelectionArea()
        content.clicked.connect(self._clicked)
        content.double_clicked.connect(self._double_clicked)
        content.swept.connect(self._swept)
        for keys, action in (
            (QKeySequence.StandardKey.SelectAll, lambda: self._select(set(self._cards))),
            (QKeySequence.StandardKey.Cancel, lambda: self._select(set())),
        ):
            shortcut = QShortcut(QKeySequence(keys), self, action)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._list = QVBoxLayout(content)
        self._list.setContentsMargins(0, 0, 8, 0)
        self._list.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 16, 16)
        layout.setSpacing(12)
        hint = label(t("group.hint"), "muted")
        layout.addLayout(row(label(t("nav.dashboard"), "title"), None, hint))
        layout.addWidget(self._found)
        layout.addWidget(self._banner)
        layout.addWidget(scroll)
        context.store.channel_changed.connect(self._refresh_card)
        context.store.link_changed.connect(self._refresh_link)
        actions.assigned.connect(self._refresh_card)
        self.rebuild()

    def rebuild(self) -> None:
        clear(self._list)
        self._cards.clear()
        self._selected.clear()
        self._links.clear()
        testers = self._context.settings.current.testers
        for tester in testers:
            self._add_tester(tester.name, tester.port)
        if not testers:
            self._add_welcome()
        self._list.addStretch()

    def show_interrupted(self, count: int) -> None:
        self._banner_text.setText(self._context.texts("interrupted.banner", n=count))
        self._banner.setVisible(count > 0)

    def show_found(self, text: str) -> None:
        """A tester that is not in use yet; empty for none."""
        self._found_text.setText(text)
        self._found.setVisible(bool(text))

    # Selecting

    def _select(self, keys: set[Key]) -> None:
        for key in keys ^ self._selected:
            self._cards[key].set_selected(key in keys)
        self._selected = set(keys)

    def _touching(self, area: QRect) -> set[Key]:
        def place(card: ChannelCard) -> QRect:
            return QRect(card.mapTo(self._area, QPoint()), card.size())

        return {key for key, card in self._cards.items() if place(card).intersects(area)}

    def _swept(self, area: QRect, ctrl: bool) -> None:
        self.setFocus()
        self._select(self._touching(area) | (self._selected if ctrl else set()))

    def _clicked(self, at: QPoint, ctrl: bool) -> None:
        self.setFocus()
        under = self._touching(QRect(at, at))
        if ctrl:
            self._select(self._selected ^ under)
            return
        self._select(under)

    def _double_clicked(self, at: QPoint) -> None:
        for key in self._touching(QRect(at, at)):
            self._select(set())
            self.channel_opened.emit(*key)

    def _open_menu(self, tester: str, channel: int, at: QPoint) -> None:
        self._make_menu((tester, channel)).popup(at)

    def _make_menu(self, key: Key) -> QMenu:
        if key in self._selected and len(self._selected) > 1:
            keys = sorted(self._selected)
            return group_menu(self._context, self._actions, keys, lambda: self._select(set()), self)
        self._select(set())
        return channel_menu(self._context, self._actions, *key, self)

    def _add_tester(self, name: str, port: str) -> None:
        self._links[name] = link = label("", "muted")
        self._list.addLayout(row(label(name, "section"), label(port, "muted"), link, None))
        grid = QGridLayout()
        grid.setSpacing(12)
        for channel in range(CHANNELS):
            card = ChannelCard(self._context, self._actions, name, channel)
            card.menu_requested.connect(self._open_menu)
            self._cards[name, channel] = card
            grid.addWidget(card, channel // COLUMNS, channel % COLUMNS)
        self._list.addLayout(grid)
        self._refresh_link(name)

    def _add_welcome(self) -> None:
        t = self._context.texts
        body = QVBoxLayout()
        body.setSpacing(12)
        body.addWidget(label(t("no_testers.title"), "section"))
        body.addWidget(label(t("no_testers.body"), "muted"))
        body.addLayout(
            row(
                button(t("add_tester"), self.add_tester_requested.emit, "primary"),
                button(t("add_demo"), self.add_demo_requested.emit),
                None,
            )
        )
        self._list.addWidget(panel(body))

    def _refresh_card(self, tester: str, channel: int) -> None:
        if card := self._cards.get((tester, channel)):
            card.refresh()

    def _refresh_link(self, tester: str) -> None:
        if tester not in self._links:
            return
        state = self._context.store.link(tester)
        link = self._links[tester]
        link.setText(self._context.texts(f"link.{state.value if state else 'none'}"))
        link.setObjectName("muted" if state in (None, LinkState.CONNECTED) else "problem")
        link.style().unpolish(link)
        link.style().polish(link)
        for channel in range(CHANNELS):
            self._refresh_card(tester, channel)
