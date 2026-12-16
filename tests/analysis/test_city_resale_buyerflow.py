import pytest

from scripts.analysis.city_resale_buyerflow import (
    interval,
    issue,
    records,
    replay,
    votes,
)


def record(b="5", l="2", period="W", m="2015-12", pub="2016-01-11"):
    return {
        "id": "abc",
        "buyers_pct": b,
        "listings_pct": l,
        "month": m,
        "published": pub,
        "period": period,
    }


def test_cutoff_year_boundary_and_freshness():
    assert issue(record()) == "2016-01-12"
    r = record(pub="2016-01-12")
    assert issue(r) == "2016-02-12"
    assert votes([r], issue(r))["F"] == 0
    assert votes([r], issue(r))["S"] == 1
    with pytest.raises(ValueError):
        issue(record(m="2015-10"))
    with pytest.raises(ValueError):
        issue(record(period="M", m="2016-01"))


def test_disagreement_and_duplicate_news():
    a = record(period="M")
    b = record("-3", "-1")
    out = votes([a, a, b], issue(a))
    assert out["S"] == out["B"] == out["D"] == 0
    assert out["M"] == 1 and out["W"] == -1
    assert not any(votes([], issue(a)).values())


def test_independent_half_steps_and_gap():
    a = record("-16.2", "-16.1")
    out = votes([a], issue(a))
    assert out["B"] == -1 and out["D"] == out["S"] == 0
    assert votes([record("2", "5")], issue(a))["D"] == -1
    assert votes([record("2", "5")], issue(a))["S"] == 0
    assert votes([record("-2", "5")], issue(a))["S"] == -1


@pytest.mark.parametrize("bad", ["NaN", "-100.1", "1.111", "", "1e2"])
def test_malformed_rates(bad):
    with pytest.raises(ValueError):
        interval(bad)


def test_signed_replay_does_not_read_truth_or_borrow_other_city():
    r = record()
    t = issue(r)
    c = {"forecast_pct": {"K": -2, "N": -1, "U": -1}, "forecast_sign": {"K": -1}}
    w = {"origin": t, "issued_on": t, "cities": {"北京": c, "武汉": c}}
    y = replay([w], {t: [r]})[0]["cities"]
    assert y["北京"]["forecast_pct"]["S"] == 1
    assert y["北京"]["forecast_pct"]["T"] == -1
    assert y["武汉"]["forecast_pct"]["S"] == -2
    with pytest.raises(ValueError):
        replay([w], {t: [record(pub=t)]})


def test_manifest_roundtrip():
    groups = records()
    assert sum(map(len, groups.values())) == 29
    assert all(t == issue(r) for t, rs in groups.items() for r in rs)
