"""A colour for each run that is compared. It stays while others come and go."""


class RunColors:
    def __init__(self, colors: tuple[str, ...]) -> None:
        self._colors = colors
        self._places: dict[int, int] = {}

    def assign(self, run_ids: list[int]) -> None:
        """At most as many runs as there are colours."""
        self._places = {run: place for run, place in self._places.items() if run in run_ids}
        for run_id in run_ids:
            if run_id not in self._places:
                taken = self._places.values()
                free = next(n for n in range(len(self._colors)) if n not in taken)
                self._places[run_id] = free

    def of(self, run_id: int) -> str:
        return self._colors[self._places[run_id]]
