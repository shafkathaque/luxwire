"""Study cases, and the evaluation of one design over every room."""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

from . import lighting as lt
from .circuits import Circuit, balance_phases, size_circuit

SOCKET_BREAKER_A = 20
# Voltage-drop budget (%). Feeder plus final circuit stays within 3 % for lighting
# and 5 % for other uses.
FEEDER_DROP, LIGHTING_DROP, SOCKET_DROP = 1.5, 1.5, 3.5
VERTICAL_RUN_M = 3.0  # rise from the switchboard to the ceiling, or drop to a socket


def _positive(obj, *names: str) -> None:
    for name in names:
        value = getattr(obj, name)
        if not (math.isfinite(value) and value > 0):
            raise ValueError(f"{name} must be a positive number")


def _fraction(obj, *names: str) -> None:
    for name in names:
        if not 0 <= getattr(obj, name) <= 1:
            raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True)
class Lighting:
    target_lux: float
    lamp_lumens: float
    lamp_watts: float
    maintenance_factor: float
    mounting_height_m: float

    def __post_init__(self) -> None:
        _positive(self, *(f.name for f in fields(self)))
        _fraction(self, "maintenance_factor")


@dataclass(frozen=True)
class Fans:
    watts: float
    area_per_fan_m2: float

    def __post_init__(self) -> None:
        _positive(self, "watts", "area_per_fan_m2")


@dataclass(frozen=True)
class Sockets:
    watts: float
    diversity: float

    def __post_init__(self) -> None:
        _positive(self, "watts")
        _fraction(self, "diversity")


@dataclass(frozen=True)
class Supply:
    voltage: float
    power_factor: float
    derating: float

    def __post_init__(self) -> None:
        _positive(self, "voltage", "power_factor", "derating")
        _fraction(self, "power_factor", "derating")


@dataclass(frozen=True)
class Usage:
    hours_per_year: float
    seat_zone_occupancy: float
    daylight_fraction: float
    daylight_depth_m: float

    def __post_init__(self) -> None:
        _positive(self, "hours_per_year")
        _fraction(self, "seat_zone_occupancy", "daylight_fraction")
        if not self.daylight_depth_m >= 0:
            raise ValueError("daylight_depth_m must not be negative")


@dataclass(frozen=True)
class Room:
    name: str
    width_m: float
    depth_m: float
    sockets: int
    feeder_m: float

    def __post_init__(self) -> None:
        _positive(self, "width_m", "depth_m", "feeder_m")
        if not isinstance(self.sockets, int) or self.sockets < 1:
            raise ValueError("sockets must be a whole number of at least 1")

    @property
    def area(self) -> float:
        return self.width_m * self.depth_m


@dataclass(frozen=True)
class Design:
    name: str
    lamp_ratio: float
    row_switching: bool
    fans_per_switch: int

    def __post_init__(self) -> None:
        _positive(self, "lamp_ratio")
        if not isinstance(self.fans_per_switch, int) or self.fans_per_switch < 1:
            raise ValueError("fans_per_switch must be a whole number of at least 1")


@dataclass(frozen=True)
class Case:
    lighting: Lighting
    fans: Fans
    sockets: Sockets
    supply: Supply
    usage: Usage
    rooms: tuple[Room, ...]
    designs: tuple[Design, ...]


@dataclass(frozen=True)
class RoomResult:
    room: Room
    lamp_rows: list[list[tuple]]
    fan_groups: list[list[tuple]]
    lux: float
    adequate: bool  # meets the target illuminance and the spacing limit
    lighting_w: float
    fan_w: float
    socket_w: float
    demand_w: float
    lighting_kwh: float
    fan_kwh: float
    circuits: tuple[Circuit, ...]  # the feeder first, then the final circuits

    @property
    def lamps(self) -> int:
        return sum(map(len, self.lamp_rows))

    @property
    def fans(self) -> int:
        return sum(map(len, self.fan_groups))

    @property
    def connected_w(self) -> float:
        return self.lighting_w + self.fan_w + self.socket_w


@dataclass(frozen=True)
class FloorResult:
    design: Design
    rooms: tuple[RoomResult, ...]
    phases: dict[str, list[str]]

    def total(self, attribute: str) -> float:
        return sum(getattr(r, attribute) for r in self.rooms)

    @property
    def energy_kwh(self) -> float:
        return self.total("lighting_kwh") + self.total("fan_kwh")

    @property
    def adequate(self) -> bool:
        return all(r.adequate for r in self.rooms)


def group_on_probability(occupancy: float, size: int) -> float:
    """Chance that a switch serving `size` zones is on: at least one is occupied."""
    return 1 - (1 - occupancy) ** size


def _circuits(case: Case, room: Room, points: list[tuple], lights_fans_w: float,
              demand_w: float) -> tuple[Circuit, ...]:
    volts, pf, derating = (case.supply.voltage, case.supply.power_factor,
                           case.supply.derating)
    common = {"voltage": volts, "derating": derating}
    # The switchboard is at the corner (0, 0); cables run parallel to the walls.
    reach = max(x + y for x, y in points) + VERTICAL_RUN_M
    out = [
        size_circuit("Feeder", demand_w, room.feeder_m, power_factor=pf,
                     max_drop_percent=FEEDER_DROP, **common),
        size_circuit("Lights and fans", lights_fans_w, reach, power_factor=pf,
                     max_drop_percent=LIGHTING_DROP, **common),
    ]
    per_circuit = int(SOCKET_BREAKER_A * volts / case.sockets.watts)
    if per_circuit < 1:
        raise ValueError("one socket exceeds the rating of a socket circuit")
    count = math.ceil(room.sockets / per_circuit)
    for i in range(count):
        n = room.sockets // count + (i < room.sockets % count)
        out.append(size_circuit(f"Sockets {i + 1}", n * case.sockets.watts,
                                room.width_m + room.depth_m + VERTICAL_RUN_M,
                                max_drop_percent=SOCKET_DROP, **common))
    return tuple(out)


def evaluate_room(case: Case, design: Design, room: Room) -> RoomResult:
    li, use = case.lighting, case.usage
    height = li.mounting_height_m
    size = (room.width_m, room.depth_m)
    uf = lt.utilisation_factor(lt.room_index(*size, height))
    light = (li.lamp_lumens, uf, li.maintenance_factor, room.area)
    needed = lt.lamps_required(li.target_lux, *light)
    rows, cols = lt.lamp_grid(math.ceil(needed * design.lamp_ratio), *size, height,
                              even=design.lamp_ratio >= 1)
    lamp_rows = lt.lamp_positions(rows, cols, *size)
    lux = lt.illuminance(rows * cols, *light)

    n_fans = math.ceil(room.area / case.fans.area_per_fan_m2)
    fans = lt.fan_positions(n_fans, rows, *size)
    step = design.fans_per_switch
    groups = [fans[i:i + step] for i in range(0, n_fans, step)]

    lighting_w = rows * cols * li.lamp_watts
    fan_w = n_fans * case.fans.watts
    socket_w = room.sockets * case.sockets.watts
    demand_w = lighting_w + fan_w + case.sockets.diversity * socket_w

    # Daylight only saves energy if the rows near the window can be switched off alone.
    daylit = sum(len(row) for row in lamp_rows
                 if design.row_switching and room.depth_m - row[0][1] <= use.daylight_depth_m)
    lamp_hours = rows * cols - daylit * use.daylight_fraction
    fans_on = sum(len(g) * group_on_probability(use.seat_zone_occupancy, len(g))
                  for g in groups)
    kwh = use.hours_per_year / 1000
    return RoomResult(
        room=room, lamp_rows=lamp_rows, fan_groups=groups, lux=lux,
        adequate=(lux >= li.target_lux - 1e-9
                  and lt.spacing_ok(rows, cols, *size, height)),
        lighting_w=lighting_w, fan_w=fan_w, socket_w=socket_w, demand_w=demand_w,
        lighting_kwh=lamp_hours * li.lamp_watts * kwh,
        fan_kwh=fans_on * case.fans.watts * kwh,
        circuits=_circuits(case, room, [p for row in lamp_rows for p in row] + fans,
                           lighting_w + fan_w, demand_w),
    )


def evaluate(case: Case, design: Design) -> FloorResult:
    rooms = tuple(evaluate_room(case, design, room) for room in case.rooms)
    return FloorResult(design, rooms, balance_phases({r.room.name: r.demand_w for r in rooms}))


def _build(cls, data, where: str):
    if not isinstance(data, dict):
        raise ValueError(f"[{where}] must be a table")
    expected = {f.name for f in fields(cls)}
    if missing := sorted(expected - data.keys()):
        raise ValueError(f"[{where}] is missing: {', '.join(missing)}")
    if unknown := sorted(data.keys() - expected):
        raise ValueError(f"[{where}] has unknown keys: {', '.join(unknown)}")
    try:
        return cls(**data)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"[{where}] {exc}") from None


def load_case(path: str | Path) -> Case:
    """Read a study case from TOML (see cases/default.toml)."""
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    sections = {"lighting": Lighting, "fans": Fans, "sockets": Sockets,
                "supply": Supply, "usage": Usage}
    parts = {key: _build(cls, raw.get(key, {}), key) for key, cls in sections.items()}
    for key, cls in (("rooms", Room), ("designs", Design)):
        items = tuple(_build(cls, d, key) for d in raw.get(key, []))
        if not items:
            raise ValueError(f"at least one [[{key}]] entry is needed")
        if len({i.name for i in items}) != len(items):
            raise ValueError(f"names in [[{key}]] must be unique")
        parts[key] = items
    return Case(**parts)
