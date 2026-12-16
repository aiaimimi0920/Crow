import pytest

from scripts.analysis.run_city_down_partial import adjust, first, rates


def fixtures() -> tuple[dict, dict, dict]:
    w = {
        "origin": "2024-12-12",
        "issued_on": "2024-12-16",
        "cities": {k: {"unanimous": k != "d"} for k in "abcd"},
    }
    r = {
        "origin": "2025-02-12",
        "issued_on": "2025-02-19",
        "reference_month": "2025-01",
        "cities": {
            k: {"ticks": [1002, 997, n]}
            for k, n in zip("abcd", (1001, 1000, 998, 1005), strict=True)
        },
    }
    return w, r, {"a": "A", "b": "B", "c": "B", "d": "B"}


def test_only_first_target_month_not_the_bridge_and_no_target_labels() -> None:
    w, r, groups = fixtures()
    assert first(w, r, r["issued_on"], groups)["counts"] == {"A": [1, 1], "B": [0, 2]}
    with pytest.raises(ValueError, match="first month"):
        first(w, r, "2025-02-18", groups)
    for k, x in (
        ("reference_month", "2024-12"),
        ("origin", "2025-03-12"),
        ("cities", {}),
    ):
        with pytest.raises(ValueError, match="first month"):
            first(w, {**r, k: x}, r["issued_on"], groups)


def test_same_panel_never_contributes_to_short_counts() -> None:
    w, r, groups = fixtures()
    s = first(w, r, r["issued_on"], groups)
    v = rates([s] * 36, [s] * 6, [s] * 6, "A")
    assert v["slow"] == [0, 72] and v["fast"] == [0, 12] and v["a"] == 0.5 / 73
    r["cities"]["a"]["ticks"][-1] = 990
    changed = first(w, r, r["issued_on"], groups)
    assert rates([changed] * 36, [changed] * 6, [changed] * 6, "A") == v
    assert rates([s], [changed], [s], "B")["b"] < rates([s], [s], [s], "B")["b"]


def test_empty_short_window_keeps_original_probability() -> None:
    r = rates([{"counts": {"A": [2, 5]}}], [], [], "B")
    assert r["a"] == r["b"] == r["lagged"]
    assert adjust(0.123, r["a"], r["b"]) == 0.123
    assert adjust(0.5, 0.2, 0.4) == pytest.approx(8 / 11)
    assert adjust(0.1, 0.2, 0.1) < 0.1 < adjust(0.1, 0.2, 0.3)
