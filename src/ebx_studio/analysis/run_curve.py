"""The readings of a run with what follows from them: which step each belongs to, and the
charge and energy moved since the start."""

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property

import numpy as np

from ebx_studio.core.cycles import cycles
from ebx_studio.core.program import ChargeStep, DischargeStep, Program
from ebx_studio.storage.history import StepRow, read_passes
from ebx_studio.storage.samples import Samples


@dataclass(frozen=True)
class StepPart:
    """One pass of a step as the user wrote it; a Pulse, OCV or HPPC step is one."""

    first: int  # places of readings
    last: int
    step: int  # place in ``Program.listed``
    cycle: tuple[int, ...]  # from 1, of the loops around it, the outermost first
    direction: int  # 1 charged, -1 discharged, 0 rested


class RunCurve:
    """``results`` are the totals of the steps that ended. They count a little more than
    the last saved reading, which came before the end."""

    def __init__(self, program: Program, samples: Samples, results: Iterable[StepRow] = ()) -> None:
        self.program = program
        self.samples = samples
        n = len(samples)
        new = np.ones(n, dtype=bool)
        new[1:] = (np.diff(samples.step_index) != 0) | (np.diff(samples.passes) != 0)
        # Jumping to the step that runs begins it again.
        new[1:] |= np.diff(samples.step_s) < 0
        self._starts = np.flatnonzero(new)
        signs = np.array([self._sign(index) for index in samples.step_index[self._starts]] or [0])
        lengths = np.diff(np.append(self._starts, n))
        self._sign_of = np.repeat(signs, lengths) if n else np.empty(0)
        ah, wh = self._gained(samples.step_ah, new), self._gained(samples.step_wh, new)
        for end, row in self._ends(results, n):
            ah[end] += max(0.0, row.capacity_ah - samples.step_ah[end])
            wh[end] += max(0.0, row.energy_wh - samples.step_wh[end])
        self.charged_ah = np.cumsum(np.where(self._sign_of > 0, ah, 0.0))
        self.discharged_ah = np.cumsum(np.where(self._sign_of < 0, ah, 0.0))
        self.charged_wh = np.cumsum(np.where(self._sign_of > 0, wh, 0.0))
        self.discharged_wh = np.cumsum(np.where(self._sign_of < 0, wh, 0.0))

    def _ends(self, results: Iterable[StepRow], n: int) -> list[tuple[int, StepRow]]:
        """The last reading of each step that has a result."""
        passes = [frozenset(read_passes(text).items()) for text in self.samples.passes_found]
        waiting: dict[object, deque[int]] = defaultdict(deque)
        for start, end in zip(self._starts, np.append(self._starts[1:], n) - 1, strict=False):
            index, code = self.samples.step_index[start], self.samples.passes[start]
            waiting[int(index), passes[code]].append(int(end))
        found = []
        for row in results:
            ends = waiting.get((row.step_index, frozenset(row.completed_passes.items())))
            if ends:  # a very short step may have no reading
                found.append((ends.popleft(), row))
        return found

    @staticmethod
    def _gained(of_step: np.ndarray, new: np.ndarray) -> np.ndarray:
        """The counter of the step starts at 0 again in every step."""
        before = np.where(new[1:], 0.0, of_step[:-1])
        return np.concatenate([of_step[:1], of_step[1:] - before])

    def _sign(self, index: int) -> int:
        step = self.program.steps[index] if index < len(self.program.steps) else None
        return isinstance(step, ChargeStep) - isinstance(step, DischargeStep)

    @property
    def power_w(self) -> np.ndarray:
        return self.samples.voltage_v * self.samples.current_a

    @cached_property
    def parts(self) -> list[StepPart]:
        found: list[tuple[int, int, tuple[int, ...]]] = []
        for start in self._starts.tolist():
            index = int(self.samples.step_index[start])
            if index >= len(self.program.steps) and found:
                continue  # read after the last step had ended: still part of it
            step = min(self.program.position(index).step, len(self.program.listed) - 1)
            passes = self.samples.completed_passes(start)
            cycle = tuple(c.number for c in cycles(self.program, index, passes))
            if not found or found[-1][1:] != (step, cycle):
                found.append((start, step, cycle))
        ends = [start - 1 for start, *_ in found[1:]] + [len(self.samples) - 1]
        return [
            StepPart(first, last, step, cycle, self._direction(first, last))
            for (first, step, cycle), last in zip(found, ends, strict=False)
        ]

    def _direction(self, first: int, last: int) -> int:
        signs = self._sign_of[first : last + 1]
        if not signs.any():
            return 0
        moved = self._signed(first, last)[-1]
        return 1 if (moved or signs.sum()) > 0 else -1

    def _signed(self, first: int, last: int) -> np.ndarray:
        """Ah since just before ``first``, charged minus discharged."""
        whole = self.charged_ah - self.discharged_ah
        before = whole[first - 1] if first else 0.0
        return whole[first : last + 1] - before

    def moved_ah(self, part: StepPart) -> np.ndarray:
        """From 0 at the start of the part, rising in the direction it mostly goes."""
        return self._signed(part.first, part.last) * (part.direction or 1)
