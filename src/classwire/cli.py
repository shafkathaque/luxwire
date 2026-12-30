"""Command-line interface: `classwire compare`, `classwire schedule`, `classwire draw`."""

from __future__ import annotations

import argparse
import sys

from .design import FloorResult, evaluate, load_case


def comparison_table(floors: list[FloorResult]) -> str:
    rows = [f"{'Design':<18}{'Lamps':>6}{'Lights W':>10}{'Total W':>9}{'kWh/yr':>9}"
            f"{'Min lux':>9}  Lighting"]
    for f in floors:
        rows.append(f"{f.design.name:<18}{f.total('lamps'):>6}{f.total('lighting_w'):>10,.0f}"
                    f"{f.total('connected_w'):>9,.0f}{f.energy_kwh:>9,.0f}"
                    f"{min(r.lux for r in f.rooms):>9.0f}  "
                    f"{'adequate' if f.adequate else 'NOT ADEQUATE'}")
    return "\n".join(rows)


def schedule(floor: FloorResult) -> str:
    rows = [f"Circuit schedule: {floor.design.name}", ""]
    rows.append(f"{'Room':<15}{'Circuit':<17}{'Load W':>7}{'Ib A':>7}{'In A':>6}"
                f"{'mm2':>6}{'m':>6}{'Drop %':>8}")
    for r in floor.rooms:
        for c in r.circuits:
            rows.append(f"{r.room.name:<15}{c.name:<17}{c.load_w:>7,.0f}{c.current_a:>7.1f}"
                        f"{c.breaker_a:>6}{c.cable_mm2:>6g}{c.length_m:>6.0f}"
                        f"{c.drop_percent:>8.2f}")
    demand = {r.room.name: r.demand_w for r in floor.rooms}
    rows += ["", "Phase allocation (room demand)"]
    for phase, names in floor.phases.items():
        rows.append(f"{phase}  {sum(demand[n] for n in names):>7,.0f} W  {', '.join(names)}")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="classwire", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("compare", "compare every design in the case"),
                       ("schedule", "print breakers, cables and phases for one design"),
                       ("draw", "write plans (PNG, DXF) and the comparison chart")):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("case", help="TOML case file")
        if name == "schedule":
            cmd.add_argument("--design", help="design name (default: the last one)")
        if name == "draw":
            cmd.add_argument("--out", default="output", help="folder (default: output)")
    args = parser.parse_args(argv)
    try:
        case = load_case(args.case)
        if args.command == "schedule":
            designs = {d.name: d for d in case.designs}
            name = args.design or case.designs[-1].name
            if name not in designs:
                raise ValueError(f"no design named {name!r}; choose from {', '.join(designs)}")
            print(schedule(evaluate(case, designs[name])))
            return 0
        floors = [evaluate(case, d) for d in case.designs]
        if args.command == "compare":
            print(comparison_table(floors))
        else:
            from .drawing import save_all

            for path in save_all(case, floors, args.out):
                print(path)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
