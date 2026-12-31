"""Turn programs, limits and checkpoints into JSON and back."""

import json
from dataclasses import fields, is_dataclass
from enum import Enum

from ebx_studio.core import (
    blocks,
    c_rate,
    cell_profile,
    conditions,
    profile,
    program,
    protection,
    run_types,
)

_CLASSES = {
    cls.__name__: cls
    for cls in (
        c_rate.Amps,
        c_rate.CRate,
        conditions.Quantity,
        conditions.Comparison,
        conditions.Criterion,
        conditions.EndCondition,
        program.StepLimits,
        program.ChargeStep,
        program.DischargeStep,
        program.RestStep,
        program.LoopStep,
        program.NeverFullStep,
        program.Program,
        profile.CurrentProfile,
        blocks.OcvStep,
        blocks.Pulse,
        blocks.SocStep,
        blocks.Level,
        blocks.HppcStep,
        blocks.PulseStep,
        protection.ChannelLimits,
        run_types.EndReason,
        run_types.Checkpoint,
        cell_profile.CellProfile,
    )
}


def register(cls: type) -> type:
    """Class decorator: let other storage types be saved too."""
    _CLASSES[cls.__name__] = cls
    return cls


def dumps(value: object) -> str:
    return json.dumps(_encode(value), allow_nan=False)


def loads(text: str) -> object:
    return _decode(json.loads(text))


def _encode(value: object) -> object:
    if isinstance(value, Enum):
        return {"type": type(value).__name__, "value": value.value}
    if is_dataclass(value):
        content = {f.name: _encode(getattr(value, f.name)) for f in fields(value)}
        return {"type": type(value).__name__, **content}
    if isinstance(value, tuple):
        return [_encode(item) for item in value]
    if isinstance(value, dict):  # loop passes: integer keys
        return {"type": "map", "items": [[key, item] for key, item in value.items()]}
    return value


def _decode(value: object) -> object:
    if isinstance(value, list):
        return tuple(_decode(item) for item in value)
    if not isinstance(value, dict):
        return value
    content = dict(value)
    name = content.pop("type")
    if name == "map":
        return {key: item for key, item in content["items"]}
    cls = _CLASSES[name]
    if issubclass(cls, Enum):
        return cls(content["value"])
    return cls(**{key: _decode(item) for key, item in content.items()})
