from datetime import date

import pytest

from scripts.analysis import city_resale_billturn as model
from scripts.analysis import run_city_resale_billturn_source as source
from src.analysis.six_month.contracts import add_months


def test_extract_signed_bills_from_the_business_not_household_section():
    text = (
        "当月人民币贷款增加7390亿元。分部门看,住户贷款增加1527亿元,其中,"
        "短期贷款增加367亿元,中长期贷款增加1160亿元;非金融企业及其他部门贷款增加5840亿元,"
        "其中,短期贷款增加3270亿元,中长期贷款增加2.35万亿元,票据融资减少80亿元。"
    )
    row = {
        "observation_month": "2012-01",
        "snapshot_sha256": "fixture",
        "flows": {"monthly": {"flow_yi": 1160, "tick_yi": 1, "text": "增加1160亿元"}},
    }
    data = source.parse(text, row)["monthly"]
    assert data["long"]["flow_yi"] == 23500 and data["long"]["tick_yi"] == 100
    assert data["bill"]["flow_yi"] == -80
    with pytest.raises(ValueError, match="number"):
        source.parse(text + "票据融资", row)
    with pytest.raises(ValueError, match="unpaired"):
        source.parse(text.replace("其他部门", "其他企业"), row)


def test_signals_exclude_release_day_coarse_amounts_and_scope_changes():
    def calendar(start, side, tick=1):
        out = {}
        for i in range(16):
            m = add_months(date(start, 1, 1), i)
            out[m] = (
                add_months(m, 1),
                {"monthly": {"flow_yi": i * side, "tick_yi": tick}},
            )
        return out

    def assess(y, tick=1, swap=False):
        cal = calendar(y, 1)
        names = {str(m)[:7]: "a" for m in cal}
        if swap:
            names[f"{y}-03"] = "b"
        return model.warning([cal, calendar(y, -1, tick), cal], names, f"{y + 1}-05-01")

    report = assess(2018)
    assert report["month"] == "2019-03" and report["votes"]["B"] == 1
    assert assess(2018, 12)["votes"]["B"] == 0
    for r in (assess(2018, swap=True), assess(2019)):
        assert (
            r["state"] == "department_break"
            and r["votes"]["H"] == 1
            and not r["votes"]["B"]
        )


def test_must_oppose_market_and_have_local_support():
    votes = dict.fromkeys("BCYPH", -1)
    f = {"N": 1, "A": 1, "D": 1}
    out = model.decide(f, votes, 1, (999, 1000))
    assert out["B"] == -0.5 and out["T"] == 1
    assert model.decide(f, votes, 1, (1000, 999))["B"] == 1
    assert model.decide(f, votes, 0, (999, 999))["B"] == 1
    assert model.decide(dict(f, A=0), votes, 1, (999, 999))["B"] == 0


def test_market_alarm_is_one_per_origin_not_one_per_city():
    ledger = {
        i: {"market": 1, "truth": truth, "votes": {"B": v}, "month": month}
        for i, (month, truth, v) in enumerate(
            [("a", -1, -1), ("a", 1, -1), ("b", -1, 0), ("c", 0, -1)]
        )
    }
    result = model.warnings(ledger, "market", "B")
    assert result["all"] == {
        "turns": 2,
        "missed": 1,
        "n": 3,
        "gained": 1,
        "lost": 1,
        "net": 0,
    }
    assert result["once"]["n"] == 2 and result["spaced"]["n"] == 1


def test_short_price_history_is_not_a_flat_market_or_a_shorter_horizon():
    m = date(2013, 1, 1)
    cal = {m: {"public_by_day": "2013-02-20", "ticks": {"a": [999]}}}
    assert model.trailing(cal, m, ["a"], "2013-03-12") is None
    row = {"trailing": None, "votes": {"B": 1}, "truth": 1}
    assert model.warnings({0: row}, "trailing", "B") == {"all": {"missing": 1}}
