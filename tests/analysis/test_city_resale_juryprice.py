from scripts.analysis.city_resale_juryprice import ballot, decision, majority, summarize


def test_strict_vote():
    assert majority([8, 1, 7]) == 0
    assert majority([9, 0, 7]) == -1
    assert majority([0, 25, 27]) == 1
    assert ballot([1001, 1000, 999], {"N": 0, "A": 1}) == {
        "M": -1,
        "Q": -1,
        "N": 0,
        "A": 1,
    }


def test_cross_pool_clock():
    local = {"M": -1, "Q": 1, "A": -1}
    other = {"M": -1, "Q": 1, "A": 1}
    assert decision(1, local, other) == ("PB", True)
    assert decision(1, local, {**other, "Q": 0}) == ("B", True)
    assert decision(1, {**local, "Q": -1}, {**other, "M": 1}) == ("CD", True)
    assert decision(-1, {**local, "M": 1, "A": 1}, {**other, "Q": -1, "A": -1}) == (
        "CD",
        True,
    )


def test_tied_reference_counts_once():
    rows = [
        {"reference": "2014-03", "origin": "2014-05-12", "net": n, "delta": 0}
        for n in (1, -1)
    ]
    s = summarize(rows)
    assert s["balance"] == [0, 0, 1] and s["outside"]["n"] == 0
