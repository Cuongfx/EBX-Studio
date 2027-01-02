"""The numbers beside the charts: under the mouse, and of a stretch of the curves."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QScrollArea

from ebx_studio.analysis.measure import Measure, Spread, measure
from ebx_studio.analysis.pieces import Axis
from ebx_studio.ui.curves.quantities import Quantity, values, written
from ebx_studio.ui.curves.selection import DrawnLine, cycle_name
from ebx_studio.ui.describe import clock, duration, step_name
from ebx_studio.ui.i18n.texts import Texts

MOST_LINES = 16


class Readings(QScrollArea):
    def __init__(self, t: Texts) -> None:
        super().__init__()
        self._t = t
        self._text = QLabel()
        self._text.setTextFormat(Qt.TextFormat.RichText)
        self._text.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._text.setWordWrap(True)
        self.setWidget(self._text)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    @property
    def text(self) -> str:
        return self._text.text()

    def show_numbers(
        self,
        lines: list[DrawnLine],
        axis: Axis,
        x: float | None,
        stretch: tuple[float, float],
        marked: bool,
    ) -> None:
        """``stretch`` is from A to B if ``marked``, else what is in view."""
        t = self._t
        top = t("curves.at_end") if x is None else f"{t('curves.at_mouse')}  {_place(x, axis)}"
        low, high = sorted(stretch)
        title = t("curves.a_to_b" if marked else "curves.in_view")
        where = f"{_place(low, axis)} – {_place(high, axis)}"
        self._text.setText(
            f"<h4>{top}</h4>{self._at(lines, x)}"
            f"<h4>{title}</h4><p>{where}</p>{self._between(lines, low, high)}"
        )

    def _at(self, lines: list[DrawnLine], x: float | None) -> str:
        found = []
        for line in lines:
            place = line.piece.last if x is None else line.piece.nearest(x)
            if place is not None:
                found.append((line, place))
        if not found:
            return f"<p>{self._t('curves.no_data')}</p>"
        if len(found) > 1:
            return self._rows(
                [
                    (line, "  ".join(_value(line, place, q) for q in list(Quantity)[:2]))
                    for line, place in found
                ]
            )
        ((line, place),) = found
        rows = [(self._t(q.value), _value(line, place, q)) for q in Quantity]
        return f"<p>{escape(self._step(line, place))}</p>{_table(rows)}"

    def _step(self, line: DrawnLine, place: int) -> str:
        curve = line.piece.curve
        part = next(it for it in curve.parts if it.first <= place <= it.last)
        name = step_name(curve.program.listed[part.step], self._t)
        text = f"{curve.program.number(part.step)}. {name}"
        return f"{cycle_name(part.cycle, self._t)} · {text}" if part.cycle else text

    def _between(self, lines: list[DrawnLine], low: float, high: float) -> str:
        found = []
        for line in lines:
            x = line.piece.x
            if x.min() <= high and x.max() >= low:
                ends = line.piece.clamped(low), line.piece.clamped(high)
                found.append((line, measure(line.piece.curve, *ends)))
        if not found:
            return f"<p>{self._t('curves.no_data')}</p>"
        if len(found) > 1:
            return self._rows([(line, self._short(m)) for line, m in found])
        return self._full(found[0][1])

    def _short(self, m: Measure) -> str:
        t, moved = self._t, []
        if m.charged_ah >= 0.0005:
            moved.append(f"{t('curves.charged')} {m.charged_ah:.3f} Ah")
        if m.discharged_ah >= 0.0005:
            moved.append(f"{t('curves.discharged')} {m.discharged_ah:.3f} Ah")
        mean = f"{t('curves.mean')} {m.voltage.mean:.3f} V"
        return "<br>".join([*moved, f"ΔV {1000 * m.voltage_step_v:+.0f} mV, {mean}"])

    def _full(self, m: Measure) -> str:
        t = self._t
        rows = [
            ("Δt", f"{clock(m.seconds)} ({duration(round(m.seconds, 1))})"),
            ("ΔV", f"{1000 * m.voltage_step_v:+.0f} mV"),
            ("ΔI", f"{m.current_step_a:+.3f} A"),
            (t("curves.charged"), f"{m.charged_ah:.3f} Ah"),
            ("", f"{m.charged_wh:.3f} Wh"),
            (t("curves.discharged"), f"{m.discharged_ah:.3f} Ah"),
            ("", f"{m.discharged_wh:.3f} Wh"),
            *self._spread(t("voltage"), m.voltage, "V", ""),
            *self._spread(t("current"), m.current, "A", "+"),
        ]
        return _table(rows)

    def _spread(self, name: str, spread: Spread, unit: str, sign: str) -> list[tuple[str, str]]:
        t = self._t
        return [
            (f"{name}, {t('curves.lowest')}", f"{spread.lowest:{sign}.3f} {unit}"),
            (t("curves.highest"), f"{spread.highest:{sign}.3f} {unit}"),
            (t("curves.mean"), f"{spread.mean:{sign}.3f} {unit}"),
        ]

    def _rows(self, rows: list[tuple[DrawnLine, str]]) -> str:
        shown = "".join(
            f'<p><span style="color:{line.color}">●</span> {escape(line.name)}<br>{text}</p>'
            for line, text in rows[:MOST_LINES]
        )
        more = len(rows) - MOST_LINES
        return shown + (f"<p>{self._t('curves.more', n=more)}</p>" if more > 0 else "")


def _place(x: float, axis: Axis) -> str:
    return clock(max(0.0, x)) if axis is Axis.TIME else f"{max(0.0, x):.3f} Ah"


def _value(line: DrawnLine, place: int, quantity: Quantity) -> str:
    return written(float(values(line.piece, quantity)[place - line.piece.first]), quantity)


def _table(rows: list[tuple[str, str]]) -> str:
    cells = "".join(
        f'<tr><td>{escape(name)}</td><td align="right"><b>{escape(value)}</b></td></tr>'
        for name, value in rows
    )
    return f'<table width="100%" cellspacing="0" cellpadding="2">{cells}</table>'
