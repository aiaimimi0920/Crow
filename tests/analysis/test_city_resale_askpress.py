"""Regression boundaries for common report pressure."""

import pytest

from scripts.analysis.city_resale_askpress import alert, local, reports, schedule, veto
from scripts.analysis.city_resale_askpress_source import extract


def test_only_resale_same_basket_explicit_sign():
    text = (
        "30城近四周平均成交面积为888万方，同比+9%，环比-3%。"
        "二手房成交及挂牌：上周20城二手房成交面积为150万方，累计同比-1%"
        "20城近四周平均成交面积为142.67万方，同比-43.3%，环比+17.5%"
        "截至2026/3/2全国城市二手房出售挂牌量指数为5.32，环比+33.7%挂牌价指数为144.87，环比-0.79%。"
    )
    assert extract(text)["yoy"] == "-43.3"
    for other in (
        text + text,
        text.replace("20城近", "12城近"),
        text.replace("+33", "33"),
    ):
        with pytest.raises(ValueError):
            extract(other)
    assert extract("建设用地挂牌出让") == {"status": "no_section"}


def test_date_conflicts_and_late_files_not_backdated():
    rows = reports()
    selected, status = schedule(rows, ["2024-07-12", "2026-02-12", "2026-03-12"])
    assert selected["2024-07-12"]["code"] != next(
        r["code"] for r in rows if r["listed"] == "2024-07-11"
    )
    assert selected["2026-02-12"]["ask"] == 0
    assert selected["2026-03-12"]["supply"] == 6.7
    assert (
        status[next(r["code"] for r in rows if r["listed"] == "2026-01-19")]
        == "bad_date"
    )


def test_max_age_initial_and_duplicate():
    r = next(r for r in reports() if r["listed"] == "2026-03-10")
    t = "2026-03-12"
    assert schedule([{**r, "end": "2026-02-12"}], [t])[0]
    assert not schedule([{**r, "end": "2026-02-11"}], [t])[0]
    assert not schedule([{**r, "linked": t, "visible": t}], [t])[0]
    with pytest.raises(ValueError):
        schedule([r], [t, t])


def test_veto_protects_credit_and_missing():
    bad = {"supply": 1, "ask": -1, "flow": -1, "yoy": 1}
    assert veto(-2, 1, -2, False, bad) == {
        "P": -2,
        "V": -2,
        "D": -2,
        "Y": -2,
        "A": -2,
        "M": 1,
        "L": -1,
        "T": -2,
    }
    for loan, article in [(True, bad), (False, None)]:
        assert set(veto(-2, 1, 1, loan, article).values()) == {1}
    assert set(veto(-2, -2, -2, False, bad).values()) == {-2}
    assert veto(-2, 1, 1, False, {**bad, "ask": 0})["P"] == 1


def test_alert_is_not_complement_of_veto():
    assert alert(-4, {"supply": -1, "ask": 0}) == {"R": 2, "S": 2, "H": 2, "E": 2}
    assert alert(-4, {"supply": 0, "ask": 0})["R"] == -4
    assert alert(-4, {"supply": -1, "ask": -0.01})["R"] == -4


def test_non_signing_trial_has_no_local_k_arm():
    t = "2026-03-12"
    cell = {
        "forecast_pct": dict.fromkeys("UJKN", -2),
        "observed_sign": -1,
        "observed_pct": -2,
    }
    rows = [{"origin": t, "issued_on": t, "cities": {"广州": cell}}]
    prior = [
        {
            "origin": t,
            "city": "广州",
            "issued": t,
            "j": -2,
            "credit": False,
            "volume": {"type": "gz"},
            "forecast": {"F": -2, "B": -2},
            "trial": {"O": 1},
        }
    ]
    seq, tape, cross = local(rows, prior, schedule(reports(), [t])[0])
    assert not tape and seq[0]["cities"]["广州"]["forecast_pct"]["P"] == -2
    assert cross["gz"]["net"] == 1
