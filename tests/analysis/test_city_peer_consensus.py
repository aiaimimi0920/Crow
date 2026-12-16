import pytest

from scripts.analysis.run_city_peer_consensus import decide, pool


def test_leave_out_and_count_flat_votes():
    c = {"forecast_pct": dict.fromkeys("UQTDZ", 2)}
    v = {str(i): {"U": -1 if i < 12 else 0, "Z": -1} for i in range(16)}
    assert decide(c, "outside", v, [1, 0, -1])["forecast_pct"]["B"] == -1
    r = decide(c, "0", v, [1, 0, -1])
    assert r["peers"] == 15 and r["opposed"]["U"] == 11
    assert [r["forecast_pct"][k] for k in "BMNX"] == [2, -1, 2, 2]
    r = decide(c, "15", v, [1, 1, -1])
    assert [r["forecast_pct"][k] for k in "BMNX"] == [2, 2, 2, -1]
    assert decide(c, "15", {}, [-1] * 3)["forecast_pct"]["B"] == 2


def test_late_missing_and_incompatible_votes():
    w = {
        "origin": "2024-01-12",
        "issued_on": "2024-01-12",
        "target_month": "2024-07",
        "reference_month": "2023-11",
    }

    def group(start):
        return {
            **w,
            "cities": {
                str(i): {"forecast_sign": {"U": 1, "Z": -1}}
                for i in range(start, start + 8)
            },
        }

    a, b = group(0), group(8)
    assert len(pool([a, b], w)) == 16
    assert not pool([a], w)
    assert not pool([a, dict(b, issued_on="2024-01-13")], w)
    with pytest.raises(ValueError, match="duplicate"):
        pool([a, a], w)
    with pytest.raises(ValueError, match="incompatible"):
        pool([a, dict(b, target_month="2024-08")], w)
