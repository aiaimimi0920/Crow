from scripts.analysis.run_city_band_market import PANEL, decide, poll


def sample(n):
    row = {
        "old": {k: [990] * 3 for k in PANEL},
        "new": {k: [999, 999, 1000] for k in PANEL[:n]},
        "overall": dict.fromkeys(PANEL, 998),
    }
    return poll([row] * 3)


def test_missing_cities_do_not_shrink_threshold_or_let_target_vote():
    k = PANEL[0]
    a = decide(k, 2, 1, 26, sample(26), [])
    assert a["peers"] == 25 and a["forecast_pct"]["A"] == -1
    assert not a["flip"] and a["forecast_pct"]["W"] == -1
    b = decide(k, 2, 1, 26, sample(27), [sample(26)])
    assert b["flip"] and b["forecast_pct"]["prior"] == 2
    assert b["forecast_pct"]["omit"] == 2
    assert not decide(k, 2, 1, 25, sample(52), [])["flip"]
    assert not decide(PANEL[-1], 2, 1, 26, sample(40), [])["eligible"]


def test_persistence_and_drop_one_have_separate_evidence():
    x = decide(PANEL[0], 2, 1, 26, sample(28), [sample(27), sample(0)])["forecast_pct"]
    assert x["prior"] == x["omit"] == -1 and x["three"] == 2
