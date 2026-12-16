import pytest

from scripts.analysis.run_city_revision_isolation import cohort, decide


def test_strict_opposition_and_new_reversals_are_separate() -> None:
    c: dict = {"flip": True, "forecast_pct": {"I": -2.0, "N": 1.0, "B": -2.0}}
    peers = [(-1, -1)] * 3 + [(1, 1)]
    assert decide(c, peers)["forecast_pct"]["B"] == -2.0
    blocked = decide(c, peers[:-1] + [(-1, 1)])
    assert blocked["forecast_pct"]["B"] == 1 and blocked["forecast_pct"]["W"] == -2.0
    tie = decide(c, peers[:2] + [(1, 1)] * 2)
    assert tie["forecast_pct"]["B"] == 1 and tie["forecast_pct"]["A"] == -2.0
    assert decide(c, [])["forecast_pct"]["B"] == 1
    c["forecast_pct"] = {"I": -2.0, "N": 1.0, "B": 1.0}
    assert (
        decide(c, peers)["forecast_pct"]["B"] == 1
        and decide(c, peers)["forecast_pct"]["M"] == -2.0
    )


def test_no_cross_day_signals() -> None:
    w = {
        "origin": "2015-03-12",
        "reference_month": "2015-02",
        "issued_on": "2015-03-18",
    }
    panels = {k: {"windows": [w]} for k in ("wide", "fresh", "replication")}
    panels["wide"] = {"windows": [{**w, "issued_on": "2015-03-19"}]}
    with pytest.raises(ValueError, match="unsynchronized"):
        cohort({"publication_proxy": panels})
