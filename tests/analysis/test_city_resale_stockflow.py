from fractions import Fraction

import pytest

from scripts.analysis import city_resale_stockflow as m
from scripts.analysis.run_city_resale_stockflow_source import read_cell


def test_printed_precision_is_preserved_and_row_must_be_unique():
    line = "北京\n5.60\n-1.10%"
    assert read_cell(line, "北京", -110) == ["5.60", "-1.10"]
    for text in [
        line + "\n" + line,
        line.replace("-1.10", "-1.1" + "1"),
        line.replace("5.60", "0"),
    ]:
        with pytest.raises(ValueError):
            read_cell(text, "北京", -110)


def test_rounding_touch_is_ambiguous():
    assert m.bounds("5.6")[0] == Fraction("5.55")
    assert m.compatible("10.0", "10.1", "0")
    assert not m.compatible("6.48", "5.67", "-12.85")
    moves, _ = m.changes([["7.4", 0]] * 3, [["7.3", 0], ["7.6", 0], ["7.2", 0]])
    assert moves == [0, 1, 1]


def test_elapsed_time_and_causality():
    row = {"甲": [["9", "0"]] * 3}
    t = {d: row for d in ("2025-03-12", "2025-06-12", "2025-10-12", "2025-11-12")}
    series, conflicts = m.prepare(t)
    assert list(series) == ["2025-06-12", "2025-11-12"]
    assert series["2025-11-12"]["甲"][2] is None
    assert not conflicts
    future = {**t, "2026-03-12": {"甲": [["4", "0"]] * 3}}
    assert m.prepare(future) == (series, {"2026-03-12": {"甲": [True] * 3}})


@pytest.mark.parametrize("s", [-1, 1])
def test_precommitted_ablation(s):
    f = {"B": -4 * s, "N": -5 * s}
    p = m.decide(f, ([s, s, 0], [], [s, s, -s], ""))
    assert p["C"] == p["A"] == p["P"] == p["H"] == 2 * s
    assert p["D"] == p["R"] == p["Y"] == p["B"] == -4 * s
    q = m.decide(f, ([s, s, s], [], None, ""))
    assert q["B"] == 2 * s and q["C"] == -4 * s and q["N"] == -5 * s
    assert m.decide(f, None)["B"] == -4 * s


def test_tied_cutoff_spends_exact_budget():
    scores = dict(enumerate([3, 2, 2, 2, 1, 0, 0, 0]))
    assert m.capture(scores, {0, 1}) == Fraction(4, 3)
    assert m.capture(scores, set(scores)) == 2
    assert m.capture({"a": 3}, {"a"}) == 0
