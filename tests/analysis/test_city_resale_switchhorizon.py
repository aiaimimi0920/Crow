import pytest

from scripts.analysis.city_resale_switchhorizon import Recent, choose, decide

X = (1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0)
UP = (X, (1, 1))
DOWN = (X, (-1, -1))
F = {"A": 1, "H": 1, "Y": -0.5, "B": 1}


def test_last_36_nonempty_months_and_cache_expiry():
    h = Recent()
    for i in range(72):
        h.add(i, [UP] if i % 2 else [])
    assert h.forecast(X) == [1, 71, [1, 1]]
    h.add(72, [])
    h.add(73, [DOWN] * 7)
    assert h.forecast(X) == [3, 73, [round(34 / 36, 9)] * 2]


def test_short_fit_cannot_use_unmatured_history():
    h = Recent()
    for i in range(35):
        h.add(i, [UP])
    with pytest.raises(ValueError, match="insufficient"):
        h.forecast(X)
    assert choose({"block": [0, 0, None, {}]}, {}, X)[0] == "cold"


def test_native_priority_before_sign_decisions():
    pos = {"B": [1, 1], "L": [1, 1]}
    c = {
        "block": [62, 50, pos, {"avg": [1, 1]}],
        "value": [50, 49, {"B": [1, -2], "L": [1, 1]}],
        "pool": [12, 0, True, None],
    }
    h = Recent()
    for i in range(50):
        h.add(i, [UP])
    record = choose(c, {True: h}, X)
    assert record[:4] == ["native", 14, 49, [1, -0.5]]
    out = decide(dict(F, B=-0.5, Y=1), record)
    assert out["B"] == out["R"] == 1 and out["P"] == -0.5


def test_native_and_borrowed_increments_never_overlap():
    for tag in ("native", "shared"):
        out = decide(dict(F, B=-0.5), [tag, 0, 35, [1, 1], [1, 1]])
        assert out["B"] == -0.5
        assert (out["T"] != 1) == (tag == "shared")
        assert (out["L"] != 1) == (tag == "native")
    out = decide(dict(F, B=-0.5, H=-0.5), None)
    assert out["B"] == 1 and out["C"] == -0.5
    with pytest.raises(ValueError, match="unmatched"):
        decide(F, ["shared", 0, 35, [1, 1], [1, 1]])
