# Classroom Electrical Service Design

A Python tool that designs the lighting, fan and socket layout of a classroom floor, sizes the breakers and cables, and compares design options by energy use **and** by whether the rooms are still bright enough.

The default case is **invented for demonstration**. Its rooms, products and usage pattern do not describe a real building.

![Floor plan](docs/figures/plan_3.png)

## Features

- Lamp count and grid from the lumen method, with a spacing check
- Fans placed between lamp rows, so blades never pass under a lamp
- Breaker and cable sizing with voltage-drop limits
- Room loads shared across three phases
- Yearly energy that accounts for how lights and fans are switched
- Floor plans as PNG, and as layered DXF for AutoCAD

## Quick start

Requires Python 3.11 or newer.

```bash
pip install -e ".[dev]"
classwire compare cases/default.toml
classwire schedule cases/default.toml --design "Zoned"
classwire draw cases/default.toml --out output
pytest
```

To study another floor, copy `cases/default.toml` and edit the rooms and designs.

## Results for the default case

Four rooms, 300 lux target:

| Design | Lamps | Lighting load | Connected load | Lights and fans | Dimmest room |
|---|---|---|---|---|---|
| Over-lit: one light switch, fans in threes | 103 | 2,060 W | 26,735 W | 5,861 kWh/yr | 460 lux |
| Half the lamps: one light switch, one switch per fan | 34 | 680 W | 25,355 W | 2,588 kWh/yr | **151 lux, too dark** |
| Zoned: switch per light row, one switch per fan | 68 | 1,360 W | 26,035 W | 3,132 kWh/yr | 302 lux |

![Comparison](docs/figures/comparison.png)

- Halving the lamps gives the lowest load, but the rooms reach only about half the target illuminance.
- The zoned design meets the target and uses 47 % less energy than the over-lit one.
- Connected load hides most of this. It differs by only 3 % between those two designs, because sockets dominate it and it ignores switching.

## Method

**Lighting.** With room index `K = W·D / (h·(W + D))` and utilisation factor `UF(K)`, the number of lamps is `N = E·A / (Φ·UF·MF)`, rounded up to a regular grid with spacing of at most 1.5 times the mounting height.

**Circuits.** Each circuit gets the smallest breaker and cable that satisfy `Ib ≤ In ≤ Iz`, with `Iz` derated, and the voltage-drop limit. Feeder and final circuit together stay within 3 % for lights and 5 % for sockets. The full load is assumed at the far end, which is conservative.

**Fan energy.** If each fan zone is occupied with probability `p`, a switch that serves `n` fans is on with probability `1 − (1 − p)ⁿ`. At `p = 0.5` that is 50 % for one fan and 87.5 % for three.

**Lighting energy.** Lamps are on whenever the room is in use. With row switching, rows near the window are off while daylight is sufficient.

## Limitations

- A study tool, not a compliance check. Real designs need local code review and a qualified engineer.
- The utilisation factors are representative values, not data for a specific product.
- Average illuminance only: no point-by-point values, glare or daylight simulation.
- Zone occupancy is treated as independent, and people are assumed to switch off what they do not need.
- No fault-level, earth-fault loop or discrimination checks. Air conditioning is not included.
- Wiring in the plans is schematic. Socket circuits are in the schedule but not drawn.

## Project layout

```
src/classwire/lighting.py   lumen method, lamp and fan positions
src/classwire/circuits.py   breakers, cables, phase balance
src/classwire/design.py     case files, evaluation of a design
src/classwire/drawing.py    plans and charts
src/classwire/cli.py        command-line interface
cases/default.toml          example floor
tests/                      hand calculations and layout checks
```

## References

1. BS 7671, *Requirements for Electrical Installations*, Appendix 4 (cable ratings and voltage drop).
2. CIBSE, *Code for Lighting* (lumen method).

## Author

Shafkat Haque. Released under the [MIT License](LICENSE).
