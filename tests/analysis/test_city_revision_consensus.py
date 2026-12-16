import pytest

from scripts.analysis.run_city_revision_consensus import predict, stability, votes


def test_count_votes_not_donor_rows_or_ties() -> None:
    pools = [frozenset("abcd"), frozenset("abc"), frozenset("ad"), frozenset("abd")]
    assert votes(pools, {"c"}, {"a", "b"}) == 1
    c = {"forecast_pct": {"N": 1.0, "I": -2.0, "M": -2.0}}
    r = predict(c, 2, 3, 4, False)
    assert r["forecast_pct"]["B"] == 1 and r["forecast_pct"]["M"] == -2
    assert predict(c, 3, 3, 4, False)["forecast_pct"]["H"] == 0.5
    with pytest.raises(ValueError, match="tallies"):
        predict(c, 3, 2, 4, False)


def test_chain_of_overlaps_and_six_month_boundary() -> None:
    c = {
        "forecast_sign": {"B": -1, "N": 1},
        "forecast_pct": {"B": -1, "N": 1},
        "observed_pct": -1,
        "observed_sign": -1,
    }
    ws = [
        {"origin": f"2020-{i:02}-12", "cities": {"a": c} if i in (1, 3, 6, 12) else {}}
        for i in range(1, 13)
    ]
    info = stability(ws, "B")
    assert info["first"]["n"] == 2 and info["drop_year_window"] == 0
