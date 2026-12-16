from datetime import date

import pytest

from scripts.analysis.run_city_annual_contrast import add_months, decide, lagged


def test_cutoff_gap_and_label_boundary():
    origin = date(2026, 1, 12)
    history = {
        str(add_months(origin, -i)): {
            "label_ready": "2025-08-15",
            "target_month": str(add_months(origin, 6 - i))[:7],
            "cities": {"甲": {"observed_pct": i, "forecast_pct": {"B": 1}}},
        }
        for i in range(6, 67, 6)
    }
    history["2025-07-12"]["label_ready"] = "2026-02-13"
    assert lagged(history, "甲", origin, str(origin)) == list(range(11, 66, 6))
    history["2025-01-12"]["label_ready"] = str(origin)
    with pytest.raises(ValueError, match="unavailable"):
        lagged(history, "甲", origin, str(origin))
    history.pop("2025-01-12")
    assert not lagged(history, "甲", origin, str(origin))


@pytest.mark.parametrize("s", [1, -1])
def test_centered_contrast_and_no_recursive_guard(s):
    f = dict.fromkeys("UQTDZB", s * 2)
    f["D"] = s

    def call(errors):
        row = decide(f, [v * s for v in errors])
        return [s * row["forecast_pct"][k] for k in "BMNX"] + [s * row["same_side_pct"]]

    assert call([]) == [2] * 5
    assert call([-3, -3] * 5) == [2, -1, 2, 2, 2]
    assert call([-2, 4] * 4 + [0, 0]) == [-1, 2, -1, 2, 2]
    assert call([-2, 4] * 3 + [0, 0] * 2) == [2, 2, -1, 2, 2]
    assert call([-2, 2] * 5) == [2] * 5
    assert call([0, 2] * 5) == [2, 2, 2, 2, 1]
    f["B"] = 0
    assert call([-10, 1] * 5) == [0] * 5
    with pytest.raises(ValueError, match="complete"):
        call([0] * 9)
