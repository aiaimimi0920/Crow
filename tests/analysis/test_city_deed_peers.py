from collections import Counter
from itertools import combinations

from scripts.analysis.city_deed_peers import apply, predict, randomization, selections


def test_exclude_entire_group_and_do_not_repeat():
    cells = {
        k: {"forecast_pct": {"N": n, "U": n}, "observed_sign": 1, "observed_pct": 1}
        for k, n in zip("甲乙丙丁", (-2, -2, -2, 2), strict=True)
    }
    w = {"origin": "2024-01-12", "cities": cells}
    clock = {
        w["origin"]: {
            "signal": {
                "current": True,
                "previous": True,
                "month": "2023-11",
                "votes": {"D": 1},
            }
        }
    }
    seen = set()
    groups = dict(zip("甲乙丙丁", "AAAB", strict=True))
    row, e = apply(w, groups, clock, seen)
    assert e["outside"] == {"A": 1, "B": -1}
    assert e["effects"]["B"] == {"n": 3, "net": 3}
    assert e["effects"]["X"] == {"n": 1, "net": -1}
    assert not e["eligible"]
    assert row["cities"]["甲"]["forecast_pct"]["B"] == 1
    cells["甲"]["observed_sign"] = -1
    assert apply(w, groups, clock, set())[0]["cities"]["甲"]["forecast_pct"]["B"] == 1
    nxt, other = apply(w, groups, clock, seen)
    f = nxt["cities"]["甲"]["forecast_pct"]
    assert other is None and f["R"] == 1 and f["B"] == f["D"] == -2


def test_ties_missing_no_reversal():
    assert set(predict(2, 0, -1, True, True).values()) == {2}
    assert set(predict(2, -1, -1, False, False).values()) == {2}
    assert set(predict(0, -1, -1, True, True).values()) == {0}
    p = predict(2, -1, 0, True, True)
    assert p["M"] == p["A"] == -1 and p["B"] == p["D"] == 2


def test_allocation_counts_keep_duplicate_points():
    seq = [3, -1, 0, 3, -2]
    for k in range(len(seq) + 1):
        assert selections(seq, k) == Counter(sum(t) for t in combinations(seq, k))
    events = [
        {
            "origin": t,
            "balance": 1,
            "strong": False,
            "eligible": i % 2 == 0,
            "effects": {"A": {"net": p}, "B": {"net": 0}},
        }
        for i, (t, p) in enumerate(
            zip(
                ("2020-02", "2020-03", "2021-02", "2021-03"),
                (4, -2, 1, -1),
                strict=True,
            )
        )
    ]
    g = randomization(events)
    assert g["year"]["total"] == 4 and g["year"]["at_least"] == 1
    assert g["month"]["total"] == 1 and g["market"]["total"] == 6
