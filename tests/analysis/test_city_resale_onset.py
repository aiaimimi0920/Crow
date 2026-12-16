from datetime import date

import numpy as np
import pytest

from scripts.analysis import city_resale_onset as m


def test_gap_competes_but_seen_price_does_not():
    cal = {
        date(2020, i, 1): {
            "public_by_day": str(date(2020, i + 1, 19)),
            "ticks": {"a": [v]},
        }
        for i, v in enumerate([1020, 990, 1005, 1010, 980, 1001], 1)
    }
    w = {"origin": "2020-03-12", "reference_month": "2020-01"}
    assert m.outcomes(cal, ["a"], w, "2020-08-01").tolist() == [[-1, 1, 0]]
    w["reference_month"] = "2020-02"
    assert m.outcomes(cal, ["a"], w, "2020-08-01").tolist() == [[0, 1, 1]]
    with pytest.raises(ValueError, match="unpublished"):
        m.outcomes(cal, ["a"], w, "2020-07-19")


def test_no_arbitrary_tie_breaks():
    assert m.select([0.6, 0.5, 0.50000000001, 0.3], 2).tolist() == [
        True,
        False,
        False,
        False,
    ]
    assert not m.select([1, 1, 1], 2).any()
    assert m.select([0.1, 0.2], 2).all()


def test_signed_risk_not_total():
    q = {
        "prior": 0.2,
        "take": dict.fromkeys("BFLDH", True),
        "last": 1,
        "p": dict.fromkeys("BFLD", (0.69, 0.16, 0.15)),
    }
    p = m.calls(-1, q)
    assert p["B"] == p["P"] == -1 and p["C"] == p["H"] == 0.5
    q["p"]["B"] = [0.6, 0.25, 0.15]
    q["take"]["B"] = False
    p = m.calls(-1, q)
    assert p["B"] == p["V"] == -1 and p["P"] == 0.5
    assert set(m.calls(0, q).values()) == {0}
    assert set(m.calls(-1, None).values()) == {-1}


def test_quiet_filter_and_competing_risk():
    x = np.zeros((20, 12))
    x[:, 0] = 1
    x[:5, 4] = 1
    y = np.zeros((20, 3))
    y[:8, 1] = 1
    y[5:7, 2] = 1
    z, slots, rate = m.forecast(x, y, x[-9:], 5)
    assert slots == 2 and rate == 2 / 15
    assert z["D"][0, 1] > z["L"][0, 1] > z["B"][0, 1]
    assert np.allclose(z["B"], z["F"])
