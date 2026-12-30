"""Average illuminance by the lumen method, and regular ceiling grids."""

from __future__ import annotations

import math
from bisect import bisect_right

# Room index -> utilisation factor. Representative of a surface-mounted LED batten
# with light ceiling and walls; replace with the manufacturer's table for real work.
UTILISATION = (
    (0.75, 0.47), (1.0, 0.54), (1.25, 0.59), (1.5, 0.63), (2.0, 0.69),
    (2.5, 0.73), (3.0, 0.76), (4.0, 0.80), (5.0, 0.83),
)
MAX_SPACING_RATIO = 1.5  # lamp spacing over mounting height, for even light
LAMP_LENGTH_M = 1.2
FAN_DIAMETER_M = 1.4


def room_index(width: float, depth: float, mounting_height: float) -> float:
    return width * depth / (mounting_height * (width + depth))


def utilisation_factor(index: float) -> float:
    """Linear interpolation in UTILISATION, held constant outside the table."""
    keys = [k for k, _ in UTILISATION]
    if index <= keys[0]:
        return UTILISATION[0][1]
    if index >= keys[-1]:
        return UTILISATION[-1][1]
    i = bisect_right(keys, index)
    (k0, u0), (k1, u1) = UTILISATION[i - 1], UTILISATION[i]
    return u0 + (u1 - u0) * (index - k0) / (k1 - k0)


def illuminance(lamps: int, lumens: float, uf: float, mf: float, area: float) -> float:
    """Maintained average illuminance in lux."""
    return lamps * lumens * uf * mf / area


def lamps_required(target: float, lumens: float, uf: float, mf: float, area: float) -> int:
    # The tolerance stops rounding error from adding a lamp to an exact answer.
    return math.ceil(target * area / (lumens * uf * mf) - 1e-9)


def spacing_ok(rows: int, cols: int, width: float, depth: float, height: float) -> bool:
    return max(width / cols, depth / rows) <= MAX_SPACING_RATIO * height + 1e-9


def lamp_grid(count: int, width: float, depth: float, height: float,
              *, even: bool = True) -> tuple[int, int]:
    """Smallest (rows, cols) with at least `count` lamps, preferring square spacing.

    Rows are parallel to the window and leave room for a fan between them.
    `even` also enforces the spacing limit.
    """
    max_rows = int(depth / (FAN_DIAMETER_M + 0.1))
    max_cols = int(width / (LAMP_LENGTH_M + 0.1))
    options = [
        (rows * cols, abs(width / cols - depth / rows), rows, cols)
        for rows in range(2, max_rows + 1)
        for cols in range(1, max_cols + 1)
        if rows * cols >= count
        and (not even or spacing_ok(rows, cols, width, depth, height))
    ]
    if not options:
        raise ValueError(f"no lamp grid fits {count} lamps in {width:g} x {depth:g} m")
    return min(options)[2:]


def lamp_positions(rows: int, cols: int, width: float, depth: float) -> list[list[tuple]]:
    """Lamp centres, one list per row, starting from the corridor side."""
    return [[((c + 0.5) * width / cols, (r + 0.5) * depth / rows) for c in range(cols)]
            for r in range(rows)]


def fan_positions(count: int, lamp_rows: int, width: float, depth: float) -> list[tuple]:
    """Fan centres midway between lamp rows, so blades never pass under a lamp."""
    gaps = lamp_rows - 1
    options = []
    for rows in range(1, min(gaps, count) + 1):
        cols = math.ceil(count / rows)
        if width / cols >= FAN_DIAMETER_M:
            options.append((abs(width / cols - depth / rows), rows))
    if not options:
        raise ValueError(f"{count} fans do not fit in {width:g} x {depth:g} m")
    rows = min(options)[1]
    out = []
    for r in range(rows):
        n = count // rows + (r < count % rows)
        gap = int((r + 0.5) * gaps / rows)
        out += [((c + 0.5) * width / n, (gap + 1) * depth / lamp_rows) for c in range(n)]
    return out
