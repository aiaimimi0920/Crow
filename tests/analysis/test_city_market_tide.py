from datetime import date

from scripts.analysis.run_city_market_tide import decide, signals


def test_same_peer_must_confirm_and_exclude_self():
    f = dict.fromkeys("UQTDZB", 2)
    yes = (-1, -1, -1, 1, 1)
    votes = {"甲": yes, "乙": yes, "丙": (-1, -1, 0, 1, 1), "丁": (-1, 1, -1, 1, 1)}

    def calls():
        result = decide("甲", f, 0, votes)
        assert result["peers"] == 3
        return [result["forecast_pct"][k] for k in "BMNX"]

    assert calls() == [2, -1, -1, 2]
    votes["丙"] = yes
    assert calls() == [-1, -1, -1, 2]
    assert decide("甲", f, 1, votes)["forecast_pct"]["B"] == 2
    votes["丙"] = votes["丁"] = (-1, -1, -1, -1, -1)
    assert calls() == [2] * 4


def test_no_partial_cohort_or_lookahead():
    m = date(2023, 1, 1)
    assert (
        signals(
            m,
            "2023-02-16",
            {m: (date(2023, 2, 17), {}), date(2022, 10, 1): (date(2022, 11, 16), {})},
            {
                "2023-01": {"public_by_day": "2023-02-16"},
                "2022-10": {"public_by_day": "2022-11-16"},
            },
        )
        == {}
    )
    assert signals(date(2013, 3, 1), "2013-04-20", {}, {}) == {}
    assert decide("甲", dict.fromkeys("UQTDZB", 1), -1, {})["forecast_pct"]["B"] == 1
