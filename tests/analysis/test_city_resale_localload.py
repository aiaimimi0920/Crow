import pytest

from scripts.analysis.city_resale_localload import comparison, flags, no_worse, strength


def test_positive_and_strictly_clear_of_peer_rounding():
    at = "2020-11-16"
    data = {"a": [999, 1005], "b": [999, 1004], "c": [999, 991], "d": [999, 1010]}
    panel = {"public_by_day": at, "ticks": data}
    assert strength(panel, at, data, "a") == {
        "own": 1005,
        "others": 1004,
        "strong": False,
    }
    data["a"][1] += 1
    assert strength(panel, at, data, "a")["strong"]
    with pytest.raises(ValueError, match="unavailable"):
        strength(panel, "2020-11-15", data, "a")
    with pytest.raises(ValueError, match="unavailable"):
        strength(panel, at, ["a", "b"], "a")
    data["a"][1], data["b"][1] = 1000, 993
    assert not strength(panel, at, data, "a")["strong"]


def test_protect_only_on_dual_strength_and_keep_unfiltered_control():
    assert flags(False, False) == "PABCD"
    assert flags(True, True) == "A"
    assert flags(True, False) == "PAC"
    assert flags(False, True) == "PAB"


def test_random_selection_stays_in_same_origin_and_report():
    def row(m, report, ys):
        return {
            "annual": {"report": report},
            "reference_month": m,
            "cities": {
                k: {"observed_sign": y, "flags": f}
                for k, y, f in zip("abc", ys, ("A", "PA", ""), strict=True)
            },
        }

    z = comparison(
        [
            row("m", "x", [1, 1, -1]),
            row("n", "x", [-1, 1, -1]),
            row("p", "y", [1, -1, 1]),
        ],
        "abc",
    )
    assert z["counts"]["first"] == 2
    assert z["counts"]["net"] == 1
    assert z["drop"] == 0
    assert z["expected"] == 1


def test_reject_recent_error_growth_even_with_more_hits():
    def tag(n, e):
        return {
            "scores": {"P": {"hits": n, "mae_pp": e}, "A": {"hits": 10, "mae_pp": 2}}
        }

    z = {"all": tag(11, 1), "recent": tag(10, 2)}
    assert no_worse(z, True)
    z["recent"] = tag(11, 2.01)
    assert not no_worse(z, True)
    z["recent"] = z["all"] = tag(10, 2)
    assert no_worse(z, False)
    assert not no_worse(z, True)
