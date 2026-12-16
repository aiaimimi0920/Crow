import pytest

from scripts.analysis import city_resale_builder as model
from scripts.analysis.run_city_resale_builder import record


def test_vintage_gaps_do_not_turn_into_confirmations():
    f = {"A": 1, "N": 2, "D": 1}
    q = model.decide(f, -2, (999, 1000), -1, None, [-1, 1])
    assert q["B"] == q["Y"] == q["P"] == q["T"] == 1
    assert q["C"] == q["L"] == -1
    r = model.decide(f, -2, (1000, 999), 0, -1, [-1, -1])
    assert r["B"] == r["H"] == r["R"] == -1 and r["Y"] == 1
    a = model.decide(f, -2, (999, 999), None, -1, [-1, -1])
    assert a["B"] == a["C"] == a["L"] == 1


def test_opposing_signals_and_local_confirmation():
    f = {"A": -1, "N": -2, "D": -1}
    q = model.decide(f, 0.3, (999, 1001), -1, 1, [1, 1])
    assert q["B"] == q["P"] == 0.3 and q["C"] == q["H"] == -1
    assert model.decide(f, 0.3, (999, 1000), -1, 1, [1, 1])["B"] == -1


def test_next_month_only_in_scoring_and_no_same_day_target(monkeypatch):
    calls = []

    def vote(index, info):
        calls.append((info["reference_month"], info["issued_on"]))
        return 1 if info["reference_month"] == "2020-06" or index == "developer" else -1

    monkeypatch.setattr(model, "agreement", vote)
    clocks = [{"reference_month": "2020-05", "issued_on": "2020-07-12"}]
    ref = {"2020-06": ("2020-07-13",)}
    out = model.lead(clocks, ref, "developer")
    assert out["both"]["developer_net"] == 1 and out["both"]["buyer_net"] == -1
    assert calls[-1] == ("2020-06", "2020-07-14")
    ref["2020-06"] = ("2020-07-12",)
    calls.clear()
    assert model.lead(clocks, ref, "developer")["all"] == {}
    assert all(m == "2020-05" for m, _ in calls)


def test_no_vote_is_not_a_correct_negative():
    q = model.evaluate_votes([({"x": 0}, -1), ({"x": 1}, 0), ({"x": 1}, -1)])
    assert q["months"] == 3 and q["neutral"] == 1 and q["x_n"] == 1 and q["x_net"] == -1
    assert record("day", [[1, 2], [5, 6]]) == ("day", (1, 5), (2, 6))
    with pytest.raises(ValueError, match="invalid developer"):
        record("day", [[True, 3], [2, 1]])
