import pytest

from scripts.analysis.city_resale_upmass import contrast, history, summary


def test_recent_quarter_does_not_enter_past_upside():
    ticks = [1001, 1004, 999] + [1000] * 21 + [1020, 1020, 1020]
    assert history(ticks) == (5, 2, 1, 6, 60)
    with pytest.raises(ValueError, match="uninterrupted"):
        history(ticks[:-1])


def sample():
    def row(q, up, d, sign):
        return {
            "stretch": (q, (up, up, 0, up, up, d, 0)),
            "observed_pct": sign,
            "observed_sign": sign,
            "mobility": None,
        }

    return {
        "origin": "2024-04-12",
        "cities": {
            "a": row("q", 2, -2, 1),
            "b": row("q", 2, -1, -1),
            "c": row("r", 1, -3, -1),
            "d": row("s", 0, -4, -1),
        },
    }


def test_quarter_budget_and_fractional_hits():
    s = summary([sample()], "2024-04", "2024-04", set())
    assert (
        s["places"] == 1
        and s["earned"]["up"] == "1/2"
        and s["large"]["random"] == "1/4"
    )
    assert s["without_city"] == "0"
    assert summary([sample()], "2024-04", "2024-04", {"a"})["places"] == 0


def test_only_multi_city_regions_count():
    s = contrast([sample()])
    assert s["within"] == 1 and s["local"] == {
        "up": "1/2",
        "random": "1/2",
        "price": "0",
        "absolute": "1/2",
    }
    assert not s["places"]
