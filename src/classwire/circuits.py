"""Breaker and cable selection for single-phase circuits.

Cable data: copper, 70 degC PVC-insulated single-core cables in conduit on a wall,
two loaded conductors (values as tabulated in BS 7671, Appendix 4, Table 4D1).
"""

from __future__ import annotations

from dataclasses import dataclass

BREAKERS_A = (6, 10, 16, 20, 25, 32, 40, 50, 63)
# mm2: (current capacity A, voltage drop mV/A/m)
CABLES = {
    1.5: (17.5, 29.0),
    2.5: (24.0, 18.0),
    4.0: (32.0, 11.0),
    6.0: (41.0, 7.3),
    10.0: (57.0, 4.4),
    16.0: (76.0, 2.8),
}


@dataclass(frozen=True)
class Circuit:
    name: str
    load_w: float
    current_a: float
    length_m: float
    breaker_a: int
    cable_mm2: float
    drop_percent: float


def size_circuit(name: str, load_w: float, length_m: float, *, voltage: float,
                 power_factor: float = 1.0, derating: float = 1.0,
                 max_drop_percent: float) -> Circuit:
    """Smallest breaker and cable with Ib <= In <= Iz and an acceptable voltage drop.

    The whole load is taken at the far end, which overestimates the drop.
    """
    current = load_w / (voltage * power_factor)
    breaker = next((b for b in BREAKERS_A if b >= current), None)
    if breaker is None:
        raise ValueError(f"{name}: {current:.0f} A exceeds the largest breaker")
    for size, (capacity, mv) in CABLES.items():
        drop = 100 * mv * current * length_m / 1000 / voltage
        if capacity * derating >= breaker and drop <= max_drop_percent:
            return Circuit(name, load_w, current, length_m, breaker, size, drop)
    raise ValueError(f"{name}: no listed cable suits {breaker} A over {length_m:.0f} m")


def balance_phases(loads: dict[str, float]) -> dict[str, list[str]]:
    """Assign loads to L1-L3, largest first, always to the least loaded phase."""
    phases: dict[str, list[str]] = {"L1": [], "L2": [], "L3": []}
    for name in sorted(loads, key=loads.get, reverse=True):
        target = min(phases, key=lambda p: sum(loads[n] for n in phases[p]))
        phases[target].append(name)
    return phases
