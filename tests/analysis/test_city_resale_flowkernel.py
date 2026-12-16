from collections import Counter
from datetime import date
from fractions import Fraction
from itertools import product

import pytest

from scripts.analysis import city_resale_flowkernel as model


@pytest.mark.parametrize("gap", [1, 2])
def test_exact_projection_against_enumerated_paths(gap):
    counts = Counter({(-1, -1): 3, (1, 0): 1, (0, 1): 2})
    result = Counter()
    for path in product((-1, 0, 1), repeat=gap + 6):
        mass = Fraction(1)
        prev = -1
        for s in path:
            total = sum(v for (i, _), v in counts.items() if i == prev)
            mass *= Fraction(2 * counts[prev, s] + 1, 2 * total + 3)
            prev = s
        result[model.direction(sum(path[gap:]))] += mass
    assert model.project_votes(counts, -1, gap) == {s: result[s] for s in (-1, 1)}
    assert result[0] > 0 and sum(result.values()) == 1


def test_leave_out_previous_state_and_release_date():
    info = {
        "origin": "2021-03-01",
        "reference_month": "2021-02",
        "issued_on": "2021-03-15",
    }
    cal = {
        date(2021, m, 1): {
            "public_by_day": "2021-03-15",
            "ticks": {"a": [1001], "b": [999], "c": [1000]},
        }
        for m in (1, 2)
    }
    keys = "abc"
    before = model.supports(cal, info, keys)
    assert before["a"][1][1] == 0
    cal[date(2021, 1, 1)]["ticks"]["a"] = [999]
    after = model.supports(cal, info, keys)
    assert before["a"] == after["a"] and before["b"] != after["b"]
    with pytest.raises(ValueError, match="unpublished"):
        model.supports(cal, dict(info, issued_on="2021-03-14"), keys)


def test_ties_and_thresholds():
    f = {"N": -2, "D": -2, "A": -1}
    edge = ({1: Fraction(2, 3)}, {1: Fraction(1, 3)})
    tie = ({1: Fraction(1, 2)}, {1: Fraction(1)})
    p = model.decide(f, edge, edge)
    assert p["R"] == p["B"] == 0.5 and p["H"] == -1
    q = model.decide(f, edge, tie)
    assert q["C"] == 0.5 and q["P"] == q["B"] == -1
    assert model.decide(dict(f, A=0), None, None)["B"] == 0


def test_count_floor_is_per_month_not_an_offset_across_months():
    def case(s, y):
        return {"forecast_sign": {"A": s}, "observed_sign": y}

    month = [case(-1, 1), case(-1, 1), case(1, -1), case(0, -1), case(1, 0), case(0, 0)]
    a = model.split_errors(month, "A")
    b = model.split_errors([case(1, -1)], "A")
    assert a["allocation"] == 2 and a["flat_cases"] == 3 and a["flat_wrong"] == 2
    assert (a + b)["count_floor"] == 2
