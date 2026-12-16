from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_relative import (
    audit,
    calls,
    features,
    predict,
    separate,
    targets,
)


def test_separation_and_location_invariance():
    x = np.arange(48).reshape(6, 2, 4) / 10
    y = np.tile([[1, -1, 0], [-1, 1, 0]], (6, 1, 1))
    d, r = separate(x, y, x[0], x[0])
    assert np.allclose(d, 0) and r[0, 0] > 0
    assert np.allclose(r.mean(0), 0)
    assert np.allclose(separate(x + 1, y, x[0] + 1, x[0] + 1)[1], r)
    p = predict(x, y, x[0], x[0])
    assert np.allclose(p["B"][0], p["P"][1])


def test_agreement_and_quiet_gate():
    s = {
        "B": np.array([[-1, -1, 1]]),
        "D": np.array([[-1, 0, -1]]),
        "H": np.array([[1]]),
    }
    p, _ = calls(1, True, s, 0)
    assert p["B"] == -0.5 and p["D"] == p["H"] == 1
    assert (
        calls(1, False, s, 0)[1]
        == calls(0, True, s, 0)[1]
        == calls(1, True, None, 0)[1]
        == {}
    )


def test_clock_cutoffs():
    b = {
        date(2019, j, 1): {"public_by_day": "2020-01-15", "ticks": {"A": [1001]}}
        for j in range(1, 13)
    }
    with pytest.raises(ValueError, match="unpublished"):
        features(b, ["A"], max(b), "2020-01-14")
    assert features(b, ["A"], max(b), "2020-01-15").shape == (1, 4)
    with pytest.raises(ValueError, match="quarter"):
        targets(b, ["A"], {"target_month": "2019-12"}, "2020-01-15")
    assert targets(b, ["A"], {"target_month": "2019-12"}, "2020-01-16").tolist() == [
        [1, 1, 1]
    ]


def test_pairs_never_cross_month_or_sign():
    def cell(s, both):
        return {
            "forecast_sign": {"N": s, "B": s},
            "observed_sign": s,
            "both": both,
            "risk": dict.fromkeys("BDHRLP", 0),
        }

    a = audit(
        [
            {
                "origin": "2019-02",
                "cities": {
                    "a": cell(1, True),
                    "b": cell(1, False),
                    "c": cell(-1, False),
                },
            },
            {"origin": "2019-03", "cities": {"a": cell(1, False)}},
        ]
    )
    assert a["pairs"] == a["twice_wins"]["B"] == 1
