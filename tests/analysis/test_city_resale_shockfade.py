import pytest

from scripts.analysis.city_resale_shockfade import decide, record


def seq(s, x, y, base=0):
    return [1000 + s * base] * 24 + [1000 + s * x, 1000 + s * y]


@pytest.mark.parametrize("s", [1, -1])
def test_local_vs_common(s):
    f = {"B": s * 4, "N": s * 3}
    a = seq(s, 8, 2, 4)
    q = record(a, seq(s, 4, 0, 3))
    assert q["strict"] and q["faded"]
    p = decide(f, q)
    assert p["B"] == p["H"] == -2 * s and p["C"] == p["R"] == p["Y"] == 4 * s
    c = decide(f, record(a, seq(s, 5, 0, 3)))
    assert c["B"] == 4 * s and c["A"] == c["C"] == -2 * s
    assert decide({"B": -4 * s, "N": 0}, q)["B"] == -4 * s


def test_ties_and_rounding():
    new = [1000] * 26
    assert record(seq(1, 7, 2), seq(1, 1, 0, -1))["new_gap"] == 2
    assert record(seq(1, 7, 2), seq(1, 0, 0, -2))["new_gap"] == 0
    assert record(seq(1, 6, 0, 6), new) is None
    assert not record(seq(1, 7, 0, 6), new)["strict"]
    q = record(seq(1, 7, 3, 5), new)
    assert q["central"] and not q["faded"]
    assert record(seq(1, 7, 2, 5), new)["faded"]
    with pytest.raises(ValueError):
        record(new[1:], new)


def test_absolute_record_and_latest_month_separate():
    a = seq(-1, 6, -1, 2)
    a[0] = 1007
    r = record(a, [1000] * 26)
    p = decide({"B": -2, "N": -2}, r)
    assert p["Y"] == p["B"] == 1 and p["H"] == -2
