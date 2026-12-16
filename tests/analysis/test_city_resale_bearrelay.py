from scripts.analysis.city_resale_bearrelay import decide, matching, quarter, strength


def test_ties_not_wins_and_reject_missing_band():
    pools = [set(range(52)), set(range(52, 68))]
    data = {i: quarter([1002 if i >= 64 else 999] * 3) for i in range(68)}
    data[0] = quarter([1002] * 3)
    v = strength(data, 0, pools)
    assert v[-1] and v[2] == [[51, 51], [12, 16]]
    assert decide([v] * 4, v[1]) == "PBC"
    assert decide([v, v, v, None], 0) == "B"
    data[63] = data[0]
    assert not strength(data, 0, pools)[-1]
    assert quarter([1001, 1002, None]) is None


def test_same_month_limit():
    rows = [
        {"origin": "a", "net": i, "actions": "P" if i == -1 else ""} for i in (1, 1, -1)
    ]
    assert matching(rows) == {
        "by_month": [["a", 1, 3, 1, 1 / 3]],
        "expected": 1 / 3,
        "best": 1,
    }
