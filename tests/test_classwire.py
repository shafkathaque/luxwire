import math
from dataclasses import replace
from pathlib import Path

import ezdxf
import pytest

from classwire import evaluate, load_case
from classwire import lighting as lt
from classwire.circuits import CABLES, balance_phases, size_circuit
from classwire.cli import main
from classwire.design import group_on_probability
from classwire.drawing import save_all

CASE_FILE = Path(__file__).parents[1] / "cases" / "default.toml"
CASE = load_case(CASE_FILE)
FLOORS = [evaluate(CASE, d) for d in CASE.designs]
ROOMS = [r for f in FLOORS for r in f.rooms]


def test_lumen_method_by_hand():
    # 8 x 8 m at 2 m: index 64 / (2 * 16) = 2, factor 0.69 straight from the table.
    uf = lt.utilisation_factor(lt.room_index(8, 8, 2))
    assert uf == pytest.approx(0.69)
    # 300 * 64 / (2400 * 0.69 * 0.8) = 14.49
    assert lt.lamps_required(300, 2400, uf, 0.8, 64) == 15
    assert lt.illuminance(15, 2400, uf, 0.8, 64) == pytest.approx(310.5)


def test_utilisation_factor_interpolates_and_is_held_at_the_ends():
    assert lt.utilisation_factor(1.75) == pytest.approx(0.66)
    assert lt.utilisation_factor(0.1) == 0.47
    assert lt.utilisation_factor(5) == lt.utilisation_factor(50) == 0.83


def test_exact_lamp_count_is_not_rounded_up():
    assert lt.lamps_required(300, 1000, 0.5, 0.6, 10) == 10


def test_grid_meets_count_and_spacing():
    rows, cols = lt.lamp_grid(16, 9, 7.5, 2.2)
    assert rows * cols == 16
    assert lt.spacing_ok(rows, cols, 9, 7.5, 2.2)
    # Few bright lamps would reach the count but leave dark patches.
    rows, cols = lt.lamp_grid(1, 12, 8, 2.2)
    assert rows * cols == 12


@pytest.mark.parametrize("result", ROOMS)
def test_layout_fits_and_fans_clear_lamps_and_each_other(result):
    radius = lt.FAN_DIAMETER_M / 2
    fans = [p for g in result.fan_groups for p in g]
    lamps = [p for row in result.lamp_rows for p in row]
    assert len(set(fans)) == math.ceil(result.room.area / CASE.fans.area_per_fan_m2)
    for x, y in fans:
        assert radius <= x <= result.room.width_m - radius
        assert radius <= y <= result.room.depth_m - radius
        assert all(abs(y - ly) >= radius for _, ly in lamps)
    for i, a in enumerate(fans):
        assert all(math.dist(a, b) >= 2 * radius for b in fans[i + 1:])


def test_circuit_sizing_by_hand():
    # 3680 W at 230 V is 16 A. Over 20 m, 1.5 mm2 drops 29 mV * 16 * 20 = 9.28 V (4.03 %)
    # and 2.5 mm2 drops 18 mV * 16 * 20 = 5.76 V (2.50 %).
    c = size_circuit("x", 3680, 20, voltage=230, max_drop_percent=4.1)
    assert (c.current_a, c.breaker_a, c.cable_mm2) == (16, 16, 1.5)
    c = size_circuit("x", 3680, 20, voltage=230, max_drop_percent=4)
    assert c.cable_mm2 == 2.5
    assert c.drop_percent == pytest.approx(100 * 5.76 / 230)


def test_derating_forces_a_larger_cable():
    c = size_circuit("x", 3680, 5, voltage=230, derating=0.8, max_drop_percent=4)
    assert c.cable_mm2 == 2.5


def test_impossible_circuits_are_rejected():
    with pytest.raises(ValueError, match="largest breaker"):
        size_circuit("x", 20000, 5, voltage=230, max_drop_percent=4)
    with pytest.raises(ValueError, match="no listed cable"):
        size_circuit("x", 10000, 500, voltage=230, max_drop_percent=1)


@pytest.mark.parametrize("result", ROOMS)
def test_every_circuit_is_protected_and_within_total_drop(result):
    feeder, lights, *sockets = result.circuits
    for c in result.circuits:
        assert c.current_a <= c.breaker_a <= CABLES[c.cable_mm2][0] * CASE.supply.derating
    assert feeder.drop_percent + lights.drop_percent <= 3
    assert all(feeder.drop_percent + s.drop_percent <= 5 for s in sockets)
    assert sum(s.load_w for s in sockets) == result.socket_w


def test_group_switching_probability():
    assert group_on_probability(0.5, 1) == 0.5
    assert group_on_probability(0.5, 3) == 0.875
    assert group_on_probability(1, 3) == 1


def test_individual_fan_switches_save_only_when_seats_are_empty():
    grouped, zoned = FLOORS[0], FLOORS[2]
    assert zoned.total("fan_w") == grouped.total("fan_w")
    assert zoned.total("fan_kwh") < grouped.total("fan_kwh")
    full = replace(CASE, usage=replace(CASE.usage, seat_zone_occupancy=1.0))
    a, b = (evaluate(full, d).total("fan_kwh") for d in (CASE.designs[0], CASE.designs[2]))
    assert a == pytest.approx(b)


def test_daylight_saves_only_with_row_switching():
    zoned = CASE.designs[2]
    single = replace(zoned, row_switching=False)
    saving = (evaluate(CASE, single).total("lighting_kwh")
              - evaluate(CASE, zoned).total("lighting_kwh"))
    assert saving > 0
    full = evaluate(CASE, single)
    assert full.total("lighting_kwh") == pytest.approx(full.total("lighting_w") * 1.6)


def test_required_lamps_meet_the_target_and_half_do_not():
    assert FLOORS[2].adequate
    assert not FLOORS[1].adequate
    assert all(r.lux < CASE.lighting.target_lux for r in FLOORS[1].rooms)


def test_phase_balancing_keeps_every_load():
    phases = balance_phases({"a": 5, "b": 4, "c": 3, "d": 2})
    assert phases == {"L1": ["a"], "L2": ["b"], "L3": ["c", "d"]}


def test_drawings_are_written_and_dxf_contents_match(tmp_path):
    paths = save_all(CASE, FLOORS, tmp_path)
    assert len(paths) == 7 and all(p.stat().st_size > 0 for p in paths)
    doc = ezdxf.readfile(tmp_path / "plan_3.dxf")
    assert not doc.audit().has_errors
    assert len(doc.modelspace().query('*[layer=="LIGHTS"]')) == FLOORS[2].total("lamps")
    sockets = sum(r.sockets for r in CASE.rooms)
    assert len(doc.modelspace().query('*[layer=="SOCKETS"]')) == sockets


@pytest.mark.parametrize(("old", "new", "message"), [
    ("target_lux = 300.0", "", "missing: target_lux"),
    ("target_lux = 300.0", "target_lux = nan", "target_lux must be a positive"),
    ("width_m = 6.5", 'width_m = "wide"', r"\[rooms\]"),
    ("fans_per_switch = 3", "fans_per_switch = 0", "fans_per_switch"),
    ("Seminar B", "Seminar A", "unique"),
    ("sockets = 3", "sockets = 3\ncolour = 1", "unknown keys: colour"),
])
def test_bad_case_files_are_explained(tmp_path, old, new, message):
    path = tmp_path / "case.toml"
    text = CASE_FILE.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    with pytest.raises(ValueError, match=message):
        load_case(path)


def test_cli(capsys, tmp_path):
    assert main(["compare", str(CASE_FILE)]) == 0
    assert "NOT ADEQUATE" in capsys.readouterr().out
    assert main(["schedule", str(CASE_FILE), "--design", "Over-lit"]) == 0
    assert "Feeder" in capsys.readouterr().out
    assert main(["schedule", str(CASE_FILE), "--design", "nope"]) == 1
    assert "choose from" in capsys.readouterr().err
    assert main(["compare", str(tmp_path / "none.toml")]) == 1
