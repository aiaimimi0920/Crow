from datetime import date

import pytest

from scripts.analysis.city_resale_springbreadth import ceiling, decide, signals


def test_frozen_wave_and_festival():
    f = decide(-2, 1, 2, 1, True, True)
    assert f["S"] == f["J"] == f["B"] == 1 and f["C"] == f["M"] == -2
    f = decide(-2, -2, 3, 2, True, False)
    assert f["S"] == f["J"] == -2 and f["G"] == f["C"] == 1
    assert decide(1, 1, 3, 2, True, True)["S"] == 1


def test_other_cities_must_be_strict_majority():
    w = {
        "reference_month": "2020-04",
        "issued_on": "2020-05-17",
        "cities": dict.fromkeys("abc"),
    }
    cal = {
        date(2020, i, 1): {
            "public_by_day": "2020-05-17",
            "ticks": {k: [999] for k in "abc"},
        }
        for i in range(1, 5)
    }
    last = cal[date(2020, 4, 1)]
    last["ticks"] = {"a": [1001], "b": [1000], "c": [1002]}
    assert signals(w, cal)["a"] == (True, False)
    last["ticks"]["b"] = [1001]
    assert signals(w, cal)["a"] == (True, True)
    last["public_by_day"] = "2020-05-18"
    with pytest.raises(ValueError):
        signals(w, cal)


def test_best_calendars_cannot_be_chosen_separately():
    panels = {
        s + "/" + k: {(2020, 2): 1, (2020, 3): -1}
        for s in ("initial", "revision")
        for k in ("primary", "external", "joint", "market52", "market16")
    }
    panels["initial/primary"] = {(2020, 2): -1, (2020, 3): 1}
    z = ceiling(panels, [2020])
    assert z["core"] == z["all"] == 0 and set(z["best"].values()) == {1}
