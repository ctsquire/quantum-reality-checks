"""Draw "how long would it take?" charts the same way in every experiment.

Needs Matplotlib, which is in the ``dev`` extra.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from matplotlib.axes import Axes

from reality_checks.shared.resource_estimates import break_even

#: Colours that stay distinct for colour-blind readers, always used in this order.
COLOURS = ("#2a78d6", "#eb6834", "#1baf7a", "#8a63d2")
#: Every line also has its own marker and dashes, so a chart still works in black and white.
MARKERS = ("s", "^", "D", "v")
DASHES: tuple[tuple[int, tuple[float, ...]], ...] = (
    (0, ()),
    (0, (6, 1.5)),
    (0, (1, 1.2)),
    (0, (7, 1.5, 1, 1.5)),
)
CLASSICAL = "#3b3a37"

_ROW_TICKS = {
    1e3: "1 thousand",
    1e6: "1 million",
    1e9: "1 billion",
    1e12: "1 trillion",
}
_TIME_TICKS = {
    1e-6: "1 microsecond",
    1e-3: "1 millisecond",
    1.0: "1 second",
    3600.0: "1 hour",
    86400.0 * 30: "1 month",
    86400.0 * 365.25 * 100: "100 years",
    86400.0 * 365.25 * 1e6: "1 million years",
    86400.0 * 365.25 * 1e10: "10 billion years",
}


def plot_break_even(
    axes: Axes,
    rows: Sequence[int],
    quantum_seconds: Mapping[str, Sequence[float]],
    classical_seconds: Sequence[float],
    classical_label: str,
    slow_classical_seconds: Sequence[float] | None = None,
) -> dict[str, float | None]:
    """Plot one line per hardware profile against a classical line and mark each break-even.

    Returns the break-even table size for each profile, or ``None`` where quantum never catches up.
    If a slower classical time is given too, the space between the two is shaded. Break-evens use
    the faster one.
    """
    if len(quantum_seconds) > len(COLOURS):
        raise ValueError(f"Show at most {len(COLOURS)} hardware profiles on one chart.")
    found: dict[str, float | None] = {}
    axes.plot(rows, classical_seconds, color=CLASSICAL, linewidth=3, label=classical_label)
    if slow_classical_seconds is not None:
        axes.fill_between(
            rows, classical_seconds, slow_classical_seconds, color=CLASSICAL, alpha=0.3, linewidth=0
        )
    for index, (label, seconds) in enumerate(quantum_seconds.items()):
        colour = COLOURS[index]
        line_style(axes, rows, seconds, index, label)
        found[label] = break_even(rows, seconds, classical_seconds)
        point = found[label]
        if point is not None:
            axes.axvline(point, color=colour, linewidth=0.8, linestyle=":")
            axes.plot(
                [point],
                [_at(point, rows, classical_seconds)],
                "o",
                color=colour,
                markeredgecolor=CLASSICAL,
                markersize=10,
                zorder=5,
            )
    axes.set(xscale="log", yscale="log", xlabel="Rows in table", ylabel="Time to answer")
    times = [*classical_seconds, *(t for line in quantum_seconds.values() for t in line)]
    axes.set_xticks(*_ticks(_ROW_TICKS, min(rows), max(rows)))
    axes.set_yticks(*_ticks(_TIME_TICKS, min(times), max(times)))
    axes.minorticks_off()
    axes.grid(alpha=0.25)
    axes.spines[["top", "right"]].set_visible(False)
    return found


def line_style(axes: Axes, x: Sequence[float], y: Sequence[float], index: int, label: str) -> None:
    """Draw the line at this position in the shared order, with its colour, dashes and marker."""
    axes.plot(
        x,
        y,
        color=COLOURS[index],
        linestyle=DASHES[index],
        marker=MARKERS[index],
        markersize=5,
        markevery=(2 * index, max(1, len(x) // 4)),
        label=label,
    )


def _ticks(names: Mapping[float, str], low: float, high: float) -> tuple[list[float], list[str]]:
    kept = {value: name for value, name in names.items() if low / 2 <= value <= high * 2}
    return list(kept), list(kept.values())


def _at(point: float, rows: Sequence[int], seconds: Sequence[float]) -> float:
    return float(np.exp(np.interp(np.log(point), np.log(rows), np.log(seconds))))
