from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_cycle import decide, diagnostics, history, project
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def make_ref():
    m = date(2020, 9, 1)
    return {
        add_months(m, j): (
            add_months(m, j + 1).replace(day=16),
            {c: 99 if i < 11 else 101 for i, c in enumerate(BASKET)},
        )
        for j in range(-6, 8)
    }


def make_call(month, revision, q):
    origin = date(2020, month, 12)
    return {
        "origin": str(origin),
        "issued_on": str(origin.replace(day=16) if revision else origin),
        "reference_month": str(add_months(origin, -1 if revision else -2))[:7],
        "target_month": str(add_months(origin, 6))[:7],
        "cities": {"北京": {"forecast_pct": dict.fromkeys("UFAQ", q)}},
    }


@pytest.mark.parametrize("old", [-1, 1])
def test_symmetric_majority_and_strong_cut(old):
    majority, minority = ("up", "down") if old == 1 else ("down", "up")
    current = dict.fromkeys("UFAQ", -2 * old)
    weak = {majority: 10, minority: 6}
    strong = {majority: 11, minority: 5}
    assert decide(current, old, strong, old)["forecast_pct"]["B"] == old
    assert decide(current, old, weak, old)["forecast_sign"] == {
        "U": -old,
        "F": -old,
        "A": -old,
        "Q": -old,
        "B": -old,
        "S": -old,
        "M": old,
        "T": old,
        "N": old,
    }
    for prev, long, latest in (
        (old, None, old),
        (old, strong, 0),
        (0, strong, old),
        (-old, strong, old),
    ):
        assert decide(current, prev, long, latest)["forecast_pct"]["B"] == -2 * old


def test_lagged_history_excludes_latest_and_strictly_requires_six():
    ref = make_ref()
    m = date(2020, 9, 1)
    at = date(2020, 11, 12)
    ref[m][1].update(dict.fromkeys(BASKET, 120))
    assert history(ref, m, at) == {"up": 5, "down": 11}
    start = min(ref)
    ref[start] = (at, ref[start][1])
    with pytest.raises(ValueError, match="unavailable"):
        history(ref, m, at)
    del ref[start]
    assert history(ref, m, at) is None


def test_initial_uses_last_initial_and_revision_uses_same_origin():
    ref = make_ref()
    previous = make_call(10, False, -8)
    first = make_call(11, False, 2)
    revision = make_call(11, True, -3)
    call = project(ref, first, previous, "initial")
    assert call["cities"]["北京"]["forecast_pct"]["B"] == -1
    assert (
        project(ref, first, None, "initial")["cities"]["北京"]["forecast_pct"]["B"] == 2
    )
    update = project(ref, revision, first, "revision")
    assert update["cities"]["北京"]["previous"] == 1
    with pytest.raises(ValueError, match="lagged"):
        project(ref, revision, previous, "revision")
    with pytest.raises(ValueError, match="original"):
        project(ref, revision, None, "revision")
    with pytest.raises(ValueError, match="lagged"):
        project(ref, first, revision, "initial")
    first["cities"]["北京"]["observed_sign"] = -1
    previous["cities"]["北京"]["observed_pct"] = 20
    for m in ref:
        if m > date(2020, 9, 1):
            ref[m][1].clear()
    assert project(ref, first, previous, "initial") == call
    first["cities"] = {next(iter(HOLDOUT_CITIES)): {}}
    with pytest.raises(ValueError, match="reserved"):
        project(ref, first, None, "initial")


def test_diagnostics_use_current_outcome_and_keep_rejected_flips_separate():
    cells = {}
    for city, latest, truth in (("北京", 1, 1), ("武汉", -1, -1)):
        c = decide(dict.fromkeys("UFAQ", -2), 1, {"up": 12, "down": 4}, latest)
        cells[city] = {**c, "observed_sign": truth, "observed_pct": truth}
    turns = diagnostics([{"cities": cells}])["1"]
    assert turns["all"]["net"] == 0
    assert turns["held"]["gained"] == turns["accepted"]["lost"] == 1
