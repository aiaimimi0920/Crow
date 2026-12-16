from datetime import date

import pytest

from scripts.analysis import city_resale_termsplit as model
from scripts.analysis.run_city_resale_termsplit_source import amounts
from src.analysis.six_month.contracts import add_months


def test_reconcile_signed_terms_and_rounded_total():
    line = "住户贷款增加1.02万亿元,其中,短期贷款减少49亿元,中长期贷款增加1.02万亿元;"
    long = {"flow_yi": 10200, "tick_yi": 100, "text": "增加1.02万亿元"}
    assert amounts(line, long)["flow_yi"] == -49
    with pytest.raises(ValueError, match="unreconciled"):
        amounts(line.replace("49亿元", "101亿元"), long)
    with pytest.raises(ValueError, match="different"):
        amounts(line, dict(long, tick_yi=1))


def test_same_day_is_excluded_and_missing_latest_is_not_replaced():
    cal = {}
    for i in range(16):
        m = add_months(date(2018, 1, 1), i)
        cal[m] = (add_months(m, 1), {"monthly": {"flow_yi": 100 - i, "tick_yi": 1}})
    before = model.evidence((cal, cal), "2019-05-01")
    assert before["month"] == "2019-03" and before["long"] == (-36, 3)
    missing = {**cal, m: (date(2019, 5, 1), {})}
    assert model.evidence((missing, missing), "2019-05-02") == {
        "state": "incomplete",
        "month": "2019-04",
    }
    with pytest.raises(ValueError, match="unmatched"):
        model.evidence((cal, missing), "2019-05-02")


def test_rules_only_reverse_updated_rises_and_respect_rounding():
    f = {"N": 2, "D": 1, "A": 1, "B": -0.5}
    ev = {"state": "paired", "long": (-4, 1), "short": (-2, 1)}
    p = model.decide(f, -0.5, ev)
    assert p["B"] == p["T"] == p["R"] == -0.5 and p["L"] == p["H"] == 1
    assert model.decide(f, 0, ev)["B"] == 1
    assert model.decide(dict(f, A=-1), 1, ev)["B"] == -1
    p = model.decide(f, -2, dict(ev, short=(1, 1)))
    assert p["B"] == p["H"] == 1 and p["L"] == p["Y"] == -1
    p = model.decide(f, -2, dict(ev, short=(2, 1)))
    assert p["R"] == p["B"] == 1 and p["H"] == -1
    p = model.decide(f, -2, {"state": "scope_break"})
    assert p["B"] == 1 and p["C"] == -0.5


def test_drop_report_removes_all_uses_of_that_release(monkeypatch):
    monkeypatch.setattr(model.flow, "audit", lambda _: {})
    cell = {
        "terms": {
            "month": "2019-03",
            "state": "paired",
            "long": (-2, 1),
            "short": (-4, 1),
        },
        "upturn": [True, True],
        "forecast_sign": {"A": 1, "B": -1},
        "observed_sign": -1,
    }
    ts = ["2019-04-12", "2019-05-12"]
    out = model.audit([{"origin": t, "cities": {"a": cell}} for t in ts])["terms"]
    assert out["drop_month"] == 1 and out["drop_report"] == 0
    assert out["multiple_dates"] == {"2019-03": ts}
