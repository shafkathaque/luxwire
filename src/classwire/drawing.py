"""Floor plans (PNG and DXF) and the design comparison chart."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import ezdxf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .design import Case, FloorResult, RoomResult
from .lighting import FAN_DIAMETER_M, LAMP_LENGTH_M

WALL_M = 0.25
CORRIDOR_M = 2.5
DOOR_M = 1.2
# layer: (plot colour, line width, AutoCAD colour index)
LAYERS = {
    "WALLS": ("#2b2b2b", 2.0, 7),
    "WINDOWS": ("#1d9bb8", 3.5, 4),
    "DOORS": ("#a87400", 1.6, 30),
    "WIRING": ("#c2536b", 0.7, 1),
    "LIGHTS": ("#d99a00", 3.0, 2),
    "FANS": ("#2867c4", 1.3, 5),
    "SOCKETS": ("#1f8a50", 1.3, 3),
    "BOARDS": ("#8436b5", 1.6, 6),
    "TEXT": ("#2b2b2b", 0.0, 7),
}
Shape = tuple[str, str, tuple]  # layer, kind, geometry


def _box(x0: float, y0: float, x1: float, y1: float) -> tuple:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


def socket_positions(result: RoomResult) -> list[tuple]:
    """Outlets shared between the two side walls."""
    room = result.room
    left = (room.sockets + 1) // 2
    out = []
    for x, n in ((0.0, left), (room.width_m, room.sockets - left)):
        out += [(x, (i + 1) * room.depth_m / (n + 1)) for i in range(n)]
    return out


def _room_shapes(result: RoomResult, x0: float) -> Iterator[Shape]:
    room = result.room
    w, d = room.width_m, room.depth_m

    def at(points) -> tuple:
        return tuple((x0 + x, y) for x, y in points)

    yield "WALLS", "line", at(_box(-WALL_M / 2, -WALL_M / 2, w + WALL_M / 2, d + WALL_M / 2))
    yield "WINDOWS", "line", at(((0.6, d + WALL_M / 2), (w - 0.6, d + WALL_M / 2)))
    yield "DOORS", "line", at(((0.8, -WALL_M / 2), (0.8, DOOR_M), (0.8 + DOOR_M, -WALL_M / 2)))
    yield "BOARDS", "line", at(_box(0.0, 0.1, 0.25, 0.6))

    # Schematic runs: along the side wall, then along each row of lamps or fans.
    for row in result.lamp_rows:
        y = row[0][1]
        yield "WIRING", "line", at(((0.15, 0.6), (0.15, y), (row[-1][0], y)))
        for x, _ in row:
            half = LAMP_LENGTH_M / 2
            yield "LIGHTS", "line", at(((x - half, y), (x + half, y)))
    for i, group in enumerate(result.fan_groups):
        riser = 0.3 + 0.05 * i
        path = [(riser, 0.6), (riser, group[0][1])]
        for x, y in group:
            path += [(path[-1][0], y), (x, y)]
        yield "WIRING", "line", at(path)
        for x, y in group:
            yield "FANS", "circle", (x0 + x, y, FAN_DIAMETER_M / 2)
            yield "FANS", "circle", (x0 + x, y, 0.1)
    for x, y in socket_positions(result):
        yield "SOCKETS", "circle", (x0 + (0.15 if x == 0 else x - 0.15), y, 0.13)
    yield "TEXT", "text", (x0 + w / 2, -0.75, room.name)
    yield "TEXT", "text", (x0 + w / 2, -1.35, f"{w:g} x {d:g} m, {result.lamps} lamps")
    yield "TEXT", "text", (x0 + w / 2, -1.95, f"{result.fans} fans, {result.lux:.0f} lux")


def plan_shapes(floor: FloorResult) -> list[Shape]:
    """The whole plan in metres, independent of the output format."""
    shapes: list[Shape] = []
    x = 0.0
    for result in floor.rooms:
        shapes += _room_shapes(result, x)
        x += result.room.width_m + WALL_M
    left, right = -WALL_M / 2, x - WALL_M / 2
    low = -WALL_M / 2 - CORRIDOR_M
    shapes.append(("WALLS", "line", ((left, -WALL_M / 2), (left, low), (right, low),
                                     (right, -WALL_M / 2))))
    return shapes


def save_plan_png(floor: FloorResult, path: Path) -> None:
    width = sum(r.room.width_m + WALL_M for r in floor.rooms)
    fig, ax = plt.subplots(figsize=(max(7, width * 0.36), 5), layout="constrained")
    for layer, kind, geo in plan_shapes(floor):
        color, line, _ = LAYERS[layer]
        order = 1 if layer == "WIRING" else 2
        if kind == "line":
            ax.plot(*zip(*geo, strict=True), color=color, lw=line, zorder=order,
                    solid_capstyle="butt")
        elif kind == "circle":
            ax.add_patch(plt.Circle(geo[:2], geo[2], fill=False, ec=color, lw=line, zorder=2))
        else:
            ax.text(*geo, ha="center", va="center", fontsize=9, color=color)
    for layer in ("LIGHTS", "FANS", "SOCKETS", "BOARDS", "WINDOWS", "WIRING"):
        ax.plot([], [], color=LAYERS[layer][0], lw=3, label=layer.capitalize())
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(f"{floor.design.name}: lighting, fan and socket layout", loc="left")
    fig.legend(loc="outside lower center", ncols=6, frameon=False)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def save_plan_dxf(floor: FloorResult, path: Path) -> None:
    """Layered drawing in metres that AutoCAD and other CAD programs can open."""
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.M
    for name, (_, _, aci) in LAYERS.items():
        doc.layers.add(name, color=aci)
    space = doc.modelspace()
    for layer, kind, geo in plan_shapes(floor):
        attribs = {"layer": layer}
        if kind == "line":
            space.add_lwpolyline(geo, dxfattribs=attribs)
        elif kind == "circle":
            space.add_circle(geo[:2], geo[2], dxfattribs=attribs)
        else:
            space.add_text(geo[2], height=0.3, dxfattribs=attribs).set_placement(
                geo[:2], align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
    doc.saveas(path)


def save_comparison(case: Case, floors: list[FloorResult], path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), layout="constrained")
    names = [f.design.name for f in floors]
    lights = [f.total("lighting_kwh") for f in floors]
    fans = [f.total("fan_kwh") for f in floors]
    axes[0].bar(names, lights, 0.55, color=LAYERS["LIGHTS"][0], label="Lights")
    axes[0].bar(names, fans, 0.55, bottom=lights, color=LAYERS["FANS"][0], label="Fans",
                edgecolor="white")
    for i, floor in enumerate(floors):
        axes[0].annotate(f"{floor.energy_kwh:,.0f}", (i, floor.energy_kwh), xytext=(0, 4),
                         textcoords="offset points", ha="center")
    axes[0].margins(y=0.12)
    axes[0].set_title("Energy for lights and fans (kWh per year)", loc="left", fontsize=11)
    axes[0].legend(frameon=False, loc="upper right")

    lowest = [min(r.lux for r in f.rooms) for f in floors]
    axes[1].bar(names, lowest, 0.55, color="#8a8f98")
    for i, lux in enumerate(lowest):
        axes[1].annotate(f"{lux:.0f}", (i, lux), xytext=(0, 4), textcoords="offset points",
                         ha="center")
    target = case.lighting.target_lux
    axes[1].axhline(target, color="#c0392b", lw=1.5, ls="--", label=f"Target: {target:g} lux")
    axes[1].set_ylim(0, 1.3 * max(*lowest, target))
    axes[1].set_title("Average illuminance in the dimmest room (lux)", loc="left", fontsize=11)
    axes[1].legend(frameon=False, loc="upper right")
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def save_all(case: Case, floors: list[FloorResult], out_dir: str | Path) -> list[Path]:
    """Write the comparison chart, and a PNG and DXF plan of every design."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / "comparison.png"]
    save_comparison(case, floors, paths[0])
    for i, floor in enumerate(floors, 1):
        for suffix, save in ((".png", save_plan_png), (".dxf", save_plan_dxf)):
            paths.append(out / f"plan_{i}{suffix}")
            save(floor, paths[-1])
    return paths
