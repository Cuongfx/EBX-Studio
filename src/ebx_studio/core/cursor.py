"""Position in a program, including how often each loop has run."""

from ebx_studio.core.program import LoopStep, Program, Step


class ProgramCursor:
    def __init__(self, program: Program) -> None:
        self._steps = program.steps
        self._passes: dict[int, int] = {}  # loop step index -> completed passes
        self._latest = program.first_index(program.latest_start)
        self.index = 0
        self._resolve_loops()

    @classmethod
    def at(cls, program: Program, index: int, passes: dict[int, int]) -> "ProgramCursor":
        cursor = cls(program)
        cursor.index = index
        cursor._passes = dict(passes)
        return cursor

    @property
    def finished(self) -> bool:
        return self.index >= len(self._steps)

    @property
    def step(self) -> Step:
        return self._steps[self.index]

    @property
    def completed_passes(self) -> dict[int, int]:
        return dict(self._passes)

    def advance(self, goto: int | None = None) -> None:
        self.index = self.index + 1 if goto is None else goto
        self._resolve_loops()
        if self.index >= self._latest:  # the loops of an earlier version are over
            self._passes = {at: n for at, n in self._passes.items() if at >= self._latest}

    def _resolve_loops(self) -> None:
        while not self.finished and isinstance(loop := self.step, LoopStep):
            passes = self._passes.get(self.index, 0) + 1
            if passes >= loop.count:
                self._passes.pop(self.index, None)
                self.index += 1
                continue
            self._passes[self.index] = passes
            for inner in range(loop.back_to, self.index):
                self._passes.pop(inner, None)
            self.index = loop.back_to
