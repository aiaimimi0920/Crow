from scripts.analysis.city_resale_depositconflict import comparisons, decide

F = {"H": 2, "A": 2, "B": -1}
EV = {"market": 1, "past": -1, "votes": {"P": -1, "B": -1}}


def test_only_opposition_to_current_market_is_an_early_turn():
    z = decide(F, 999, EV)
    assert z["B"] == z["Y"] == z["P"] == z["C"] == -1
    assert z["L"] == z["R"] == 2 and z["T"] == 1
    z = decide(F, 999, dict(EV, market=-1))
    assert z["R"] == z["C"] == -1 and z["B"] == 2
    z = decide(F, 999, dict(EV, market=0))
    assert z["R"] == z["B"] == 2 and z["C"] == -1


def test_flat_local_quote_and_credit_only_control():
    assert decide(F, 1000, EV)["P"] == -1 and decide(F, 1000, EV)["B"] == 2
    z = decide(F, 999, dict(EV, votes={"B": 0, "P": -1}))
    assert z["B"] == 2 and z["Y"] == -1
    assert decide(dict(F, H=-1), 999, EV)["T"] == -1


def test_first_release_can_agree_before_subsequent_disagreement():
    a = dict(EV, truth=1, month="m")
    b = dict(EV, truth=-1, market=-1, month="m")
    c = dict(EV, truth=0, month="n")
    q = comparisons({"t2": a, "t1": b, "t3": c}, "market")
    assert q["oppose"]["net"] == -1 and q["oppose"]["n"] == 2
    assert q["first_oppose"]["n"] == 1 and q["first_oppose"]["net"] == 0
    assert q["first_agree"]["hits"] == 1
