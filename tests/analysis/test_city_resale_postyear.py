from scripts.analysis.city_resale_postyear import flags, ratios, select


def test_seasonality():
    assert not ratios([2, 4], [1, 2], [5, 6], [3, 4])
    assert ratios([12, 14], [10, 11], [9, 10], [6, 7]) == {
        "ratios": [[12, 14, 9, 10], [72, 98, 90, 110]],
        "plain": [12, 14, 10, 11],
    }


def test_level_and_pace_require_small_call():
    def city(level, pace, size):
        return {
            "ratios": [[level, level, 10, 10], [pace, pace, 10, 10]],
            "magnitude": size,
            "plain": [pace, pace, 10, 10],
        }

    pool = {k: city(11, 11, 2) for k in "abc"}
    pool["d"] = city(14, 13, 1)
    assert flags("d", pool, -1) == "PBCD"
    pool["d"] = city(14, 13, 2)
    assert flags("d", pool, -1) == "BCD"
    pool["d"] = city(10, 13, 1)
    assert flags("d", pool, -1) == "CD"
    pool["d"] = city(8, 9, 1)
    assert flags("d", pool, 1) == "PBCD"


def test_prior_year_must_already_be_visible():
    reports = {
        m: {
            "ready": "2025-01-01",
            "units": {"revenue": "万元", "sent": "万件"},
            "cities": {"甲": {"revenue": [x, x + 1]}},
        }
        for m, x in (("2024-06", 5), ("2024-07", 8), ("2025-06", 7), ("2025-07", 12))
    }
    reports["2025-07"]["units"] = {"handled": "万件", "revenue": "万元"}
    t = "2025-09-12"
    assert select(reports, t, t, 0)[1] == "handled"
    reports["2024-06"]["ready"] = t
    assert select(reports, t, t, 0) == ("2025-07", None, {})
