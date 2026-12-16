from datetime import date

import pytest

from scripts.analysis.city_fold_calibration import features, predict, replay


def test_exact_boundaries_and_rounding():
    assert features([1000] * 3, 0) is None
    for d in range(4):
        for edge, b in ((3, 1), (10, 2), (30, 3)):
            f = features([1000, 1000, 1000 + edge * 2**d], edge / 10 * (-1) ** d)
            assert f == {"layer": d, "band": b, "stable": True, "opposite": bool(d % 2)}
    assert not features([1000, 1000, 1001], 0.1)["stable"]
    assert features([1003, 1000, 999], -0.09985)["opposite"] is False
    with pytest.raises(ValueError, match="unmatched"):
        features([1000, 1000, 1004], 0.2)


def test_estimate_fallback_and_direction_controls():
    f = features([1003, 1000, 1000], -0.15)
    table = {
        (None, None): (0.9, 1, 39),
        (None, 0): (0.4, -2, 38),
        (1, None): (0.5, -1, 37),
    }
    p, r = predict(-0.15, f, table)
    assert r["B"][-1] == "D"
    assert p == {"N": -0.15, "B": 2, "D": 2, "L": -0.15, "C": -1, "H": -0.15, "R": 0.15}
    table[1, 0] = (0.4, 1.3, 36)
    p, r = predict(-0.15, f, table)
    assert p["B"] == p["H"] == -1.3 and p["R"] == -0.15
    assert r["B"] == (0.4, 1.3, 36, "B")
    assert set(predict(0, None, table)[0].values()) == {0}


def test_maturity_group_exclusion_and_month_weights():
    ids = {"a": "x", "b": "x", "c": "y", "d": "y", "e": "y", "f": "z"}
    cal = {
        date(2013, m, 1): {
            "ticks": {k: [1004 if m == 3 else 1000] for k in ids},
            "public_by_day": "2013-04-01",
        }
        for m in (1, 2, 3)
    }
    clock = {}
    ws = []
    for i in range(38):
        day = str(date(2014 + i // 12, 1 + i % 12, 12))
        ready = "2017-01-12" if i == 35 else "2018-01-12" if i > 35 else "2016-12-11"
        clock[day] = {
            "issued_on": day,
            "reference_month": "2013-03",
            "label_ready": ready,
        }
        cells = {}
        for k in ids:
            y = -2 if k == "c" or (i % 2 and k in "de") else 3
            if i % 2 and k in "de":
                continue
            cells[k] = {
                "forecast_pct": {"N": 0.4, "U": 0.4},
                "observed_pct": y,
                "observed_sign": 1 if y > 0 else -1,
            }
        ws.append({"origin": day, "cities": cells})
    rows = replay(ws, clock, cal, ids, {"x", "y"})
    assert not rows[36]["cities"]["a"]["confidence"]
    # Month 37 cannot train on itself. The 37th label is set after the final call.
    assert rows[-1]["cities"]["a"]["confidence"]["B"][0] == pytest.approx(1 / 3)
    assert rows[-1]["cities"]["c"]["confidence"]["B"] == (1, 3, 36, "B")
    assert rows[-1]["cities"]["a"]["confidence"]["B"][1:] == (0.5, 36, "B")
    cal[date(2013, 2, 1)]["public_by_day"] = "2014-01-13"
    with pytest.raises(ValueError, match="unpublished"):
        replay(ws, clock, cal, ids, {"x", "y"})
