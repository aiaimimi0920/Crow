import pytest

from scripts.analysis.city_resale_breadthstability import decide, state, support, upper


@pytest.mark.parametrize("h", [-1, 1])
def test_exact_threshold_and_zero_support(h):
    flat = [1000] * 3
    assert state([flat] * 4, h, [0] * 3) == (False, False)
    assert state([flat] * 4, h, [h] * 3) == (True, False)
    a = [1000 + h, 1000, 1000]
    assert state([a, a, flat, flat], h, [0] * 3) == (True, False)
    rows = {
        k: [1000 + h] * 3 + [1000 + h * x, 1000, 1000]
        for k, x in enumerate([10, 1, 1, 0])
    }
    result = support(rows, {k: k for k in rows}, h)
    assert result["failed"] == [0]
    assert result["shifts"] == [result["old"] * result["new"], 729]
    with pytest.raises(ValueError, match="invalid stress"):
        support(rows, {k: 1 for k in rows}, h)


def test_majority_is_strict():
    assert decide([3, 3], [729, 729]) == "PABCD"
    assert decide([1, 2], [729, 729]) == "BD"
    assert decide([2, 3], [365, 729]) == "CD"


def test_shared_cut_and_tied_scores():
    def row(a, b, g, r):
        return {"province": [a, 2], "shift": [b, 3], "gain": g, "recent": r}

    z = upper(
        {
            "first": [row(1, 3, 2, False), row(2, 2, -1, True)],
            "second": [row(2, 2, 1, True), row(1, 3, -1, True)],
        }
    )
    assert z["bounds"]["first"] == {"all": 2, "recent_safe": 2}
    assert z["common_positive"] == 0
    assert z["pairs"] == 4
