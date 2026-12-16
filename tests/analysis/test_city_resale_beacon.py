from scripts.analysis.city_resale_beacon import LEAD, compare, predict


def test_full_agreement_slowing_and_exclusion():
    forecast = dict.fromkeys("UQTDZXN", 1)
    votes = dict.fromkeys(LEAD, -1)
    ticks = [1010] * 3 + [1001] * 3
    p, s = predict(forecast, "武汉", ticks, votes, dict.fromkeys(LEAD, 0))
    assert s == 1 and p["B"] == -0.5 and p["R"] == 1
    assert predict(forecast, "北京", ticks, votes, votes)[0]["B"] == 1
    assert predict({**forecast, "Q": -1}, "武汉", ticks, votes, votes)[1] == 0
    assert predict(forecast, "武汉", None, votes, votes)[1] == 0


def test_flat_vote_and_lag():
    f = {"U": -1, "N": -1}
    votes = dict.fromkeys(LEAD, 1)
    p, s = predict(f, "宜昌", [990] * 3 + [999] * 3, {**votes, "广州": 0}, votes)
    assert s == -1 and p["A"] == p["L"] == 0.5 and p["B"] == -1
    p, s = predict(f, "宜昌", [990] * 6, votes, votes)
    assert not s and p["D"] == 0.5 and p["B"] == -1


def test_compare_excludes_each_triplets_own_targets():
    names = (*LEAD, "武汉")
    votes = dict.fromkeys(names, -1)
    cities = {
        k: {"eligible": 1, "observed_sign": 1 if k == "武汉" else -1, "votes": votes}
        for k in names
    }
    group = compare([{"cities": cities}])
    assert group == {"n": 4, "net": -1, "below": 0, "histogram": {-1: 1, 1: 3}}
