from datetime import date

import pytest

from scripts.analysis.city_resale_bankshift import audit, mature, point, rank
from src.analysis.six_month.contracts import add_months


def windows():
    out = []
    for i in range(14):
        origin = str(add_months(date(2015, 1, 12), i))
        tag = {"after": [1, i % 3, 1, 0], "same": [1, 0, 1, int(i == 12)]}
        out.append(
            {
                "origin": origin,
                "issued_on": origin,
                "plans": {"property": tag, "bank": tag},
            }
        )
    return out


def test_prior_quarters_and_ties():
    w = windows()
    assert rank(w, 11) is None
    assert rank(w, 12) == {"same": [-4, -4], "after": [0, 0]}
    w[0]["plans"] = {"skip": "history"}
    assert rank(w, 12) is None


def test_reject_equal_issue_day():
    w = windows()
    w[6]["issued_on"] = w[12]["issued_on"]
    with pytest.raises(ValueError, match="noncausal"):
        rank(w, 12)


def test_signed_axis_and_ablation():
    p = {"after": [1, 2], "same": [-3, -4]}
    assert point(1, False, p, "P") is None
    assert point(-1, False, p, "A") == (1, -2)
    assert [point(1, True, p, a) for a in "PBCD"] == [(-1, 2), (-1, 0), (0, 2), (3, -4)]
    assert point(0, True, p, "D") is None


def test_strict_maturity():
    w = windows()[0]
    at = date(2015, 9, 12)
    cal: dict = {date(2015, i, 1): (at, {}) for i in range(2, 8)}
    assert not mature(cal, w, date(2015, 7, 1), at)
    with pytest.raises(ValueError, match="published"):
        mature(cal, w, date(2015, 8, 1), at)
    assert mature(cal, w, date(2015, 8, 1), date(2015, 9, 13))


def test_split_ceiling_can_disappear():
    rows = []
    for i in range(3):
        c = {
            "forecast_sign": {"J": 1},
            "eligible": True,
            "observed_sign": 1 if i == 2 else -1,
        }
        p = {field: [1, 1] for field in ("same", "after")}
        rows.append(
            {
                "origin": str(2015 + i) + "-01-12",
                "plans": {"position": p},
                "cities": {"k": c},
            }
        )
    d = audit(rows, ["k"])["P"]
    assert d["net"] == 1 and d["after_years"] == 0 and d["actions"] == 3
