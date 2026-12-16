import pytest

from scripts.analysis.city_resale_rentturn import ceiling, decide, flags, pulse


@pytest.mark.parametrize("d", [-1, 1])
def test_half_steps_and_local_conditions(d):
    p = {"absolute": d * 2, "relative": d * 3}
    assert flags(p, d) == set("PARC")
    assert flags({"absolute": d, "relative": d * 2}, d) == {"C"}
    f = decide(-d, 1000 - d, 1000 + d, p, None)
    assert f["P"] == d / 2 and f["T"] == -d
    for m, y in [(1000, 1000 - d), (1000 + d, 1000), (1000 - d, 1000 - d)]:
        assert decide(-d, y, m, p, p)["C"] == -d


def test_disallow_rebase_and_late_middle_month():
    series = {
        m: {"at": "2026-01-01", "rent": [0, i], "service": [0, 0]}
        for i, m in enumerate(("2025-12", "2026-01", "2026-02", "2026-03", "2026-04"))
    }
    assert not pulse(series, "2026-03", "2026-04-12")
    assert pulse(series, "2026-04", "2026-05-12")["absolute"] == 3
    series["2026-02"]["at"] = "2026-05-12"
    assert not pulse(series, "2026-04", "2026-05-12")


def test_hindsight_cannot_choose_within_batch():
    def row(d, y):
        return {"forecast_sign": {"C": d, "L": -d}, "observed_sign": y}

    seq = [
        {
            "origin": "2024-01-12",
            "cities": {"a": row(1, 1), "b": row(1, -1), "c": row(-1, -1)},
        }
    ]
    result = ceiling(seq)
    assert result["city"]["possible"] == 2
    assert result["whole"]["possible"] == 1
    assert result["whole"]["after_one"] == 0
