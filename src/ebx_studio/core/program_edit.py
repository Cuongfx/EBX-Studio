"""Insert, remove and move steps while loops and jumps keep their targets."""

from collections.abc import Callable
from dataclasses import replace

from ebx_studio.core.program import ChargeStep, DischargeStep, LoopStep, NeverFullStep, Step

type Steps = tuple[Step, ...]


def insert(steps: Steps, index: int, step: Step) -> Steps:
    """``step`` must refer to positions as they are after the insertion."""
    shifted = remap(steps, lambda target: target + (target >= index))
    return (*shifted[:index], step, *shifted[index:])


def duplicate(steps: Steps, index: int) -> Steps:
    """The copy comes right after the step."""
    (copy,) = remap((steps[index],), lambda target: target + (target > index))
    return insert(steps, index + 1, copy)


def remove(steps: Steps, index: int) -> Steps:
    """What pointed at the removed step now points at the one after it."""
    rest = (*steps[:index], *steps[index + 1 :])
    return remap(rest, lambda target: target - (target > index))


def move(steps: Steps, source: int, target: int) -> Steps:
    order = list(range(len(steps)))
    order.insert(target, order.pop(source))
    new_index = {old: new for new, old in enumerate(order)} | {len(steps): len(steps)}
    return remap(tuple(steps[old] for old in order), lambda old: new_index.get(old, old))


def sample_all(steps: Steps, every_s: float | None) -> Steps:
    """The same saving interval for every step; None saves every reading."""
    return tuple(
        step
        if isinstance(step, LoopStep | NeverFullStep)
        else replace(step, sample_every_s=every_s)
        for step in steps
    )


def remap(steps: Steps, new_target: Callable[[int], int]) -> Steps:
    """The same steps with every loop and jump target replaced."""

    def jump(target: int | None) -> int | None:
        return None if target is None else new_target(target)

    result: list[Step] = []
    for step in steps:
        if isinstance(step, LoopStep):
            step = replace(step, back_to=new_target(step.back_to))
        elif isinstance(step, ChargeStep | DischargeStep):
            conditions = tuple(replace(c, goto=jump(c.goto)) for c in step.end_when)
            step = replace(step, end_when=conditions, goto_at_cutoff=jump(step.goto_at_cutoff))
        result.append(step)
    return tuple(result)
