"""Back and forward through what was looked at."""


class ViewHistory[View]:
    def __init__(self, first: View) -> None:
        self._views = [first]
        self._at = 0

    def add(self, view: View) -> None:
        """What was undone before is forgotten."""
        if view != self._views[self._at]:
            self._views[self._at + 1 :] = [view]
            self._at += 1

    @property
    def can_go_back(self) -> bool:
        return self._at > 0

    @property
    def can_go_forward(self) -> bool:
        return self._at + 1 < len(self._views)

    def back(self) -> View:
        self._at = max(0, self._at - 1)
        return self._views[self._at]

    def forward(self) -> View:
        self._at = min(len(self._views) - 1, self._at + 1)
        return self._views[self._at]
