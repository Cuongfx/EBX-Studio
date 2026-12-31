"""Type the name under which runs are saved, and see what it becomes."""

from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

from ebx_studio.storage.history import History
from ebx_studio.storage.run_names import MAX_TYPED, run_name
from ebx_studio.ui.context import Context
from ebx_studio.ui.widgets import ask, label

_SHOWN = 3


class NameField(QWidget):
    def __init__(self, context: Context) -> None:
        super().__init__()
        self._t = context.texts
        history = History(context.database)
        self._taken = {name.casefold() for name in history.names()}
        history.close()
        self._keys: list[tuple[str, int]] = []
        self._edit = QLineEdit()
        self._edit.setMaxLength(MAX_TYPED)
        self._edit.textChanged.connect(self._show)
        self._result = label("", "muted", wrap=True)
        self._warning = label("", "problem", wrap=True)
        self._interrupted = context.interrupted
        self._gives_up = label("", "problem", wrap=True)
        self.replace = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self._edit)
        layout.addWidget(self._result)
        layout.addWidget(self._warning)
        layout.addWidget(self._gives_up)
        self.setFocusProxy(self._edit)

    @property
    def text(self) -> str:
        """Without anything typed, the name of the program."""
        return self._edit.text().strip() or self._edit.placeholderText()

    def set_default(self, program: str) -> None:
        self._edit.setPlaceholderText(program[:MAX_TYPED])
        self._show()

    def set_channels(self, keys: list[tuple[str, int]]) -> None:
        self._keys = keys
        self._show()

    def settle(self) -> bool:
        """Call before starting. If a name is taken the user replaces the older
        data (``replace``) or stays to type another name (False)."""
        self.replace = False
        if not (taken := self._in_use()):
            return True
        question = self._t("name.replace.ask", names=_some(taken))
        yes, no = self._t("replace"), self._t("name.change")
        self.replace = ask(self, self._t, question, yes, careful=True, no=no)
        if not self.replace:
            self._edit.setFocus()
            self._edit.selectAll()
        return self.replace

    def _names(self) -> list[str]:
        return [run_name(self.text, *key) for key in self._keys]

    def _in_use(self) -> list[str]:
        return [name for name in self._names() if name.casefold() in self._taken]

    def _show(self) -> None:
        names, taken = self._names(), self._in_use()
        self._result.setText(f"{self._t('name.result')}\n{_some(names)}" if names else "")
        self._warning.setText(self._t("name.taken", n=len(taken)) if taken else "")
        self._warning.setVisible(bool(taken))
        lost = [f"{key[0]}, {self._t('channel', n=key[1] + 1)}" for key in self._keys_given_up()]
        self._gives_up.setText(self._t("start.gives_up", places=_some(lost)) if lost else "")
        self._gives_up.setVisible(bool(lost))

    def _keys_given_up(self) -> list[tuple[str, int]]:
        """Where a run that was cut short could still go on, until a new one starts."""
        return [key for key in self._keys if key in self._interrupted]


def _some(names: list[str]) -> str:
    more = [f"… (+{len(names) - _SHOWN})"] if len(names) > _SHOWN else []
    return "\n".join([*names[:_SHOWN], *more])
