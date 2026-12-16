from datetime import date

import pytest

from scripts.analysis.city_resale_overlay import LAYERS, score
from scripts.analysis.city_resale_rebase import replace_month
from scripts.analysis.city_resale_repair import SEP
from scripts.analysis.run_city_resale_rebase import audit


def test_reprice_only_the_approved_vintage():
    day = date(2015, 10, 23)
    cal = {
        SEP: (day, {"city": 102.3}),
        date(2015, 8, 1): (date(2015, 9, 18), {"city": 102}),
    }
    changes = {"city": {"old": [1023, 1072], "cn": [1014, 1173]}}
    new = replace_month(cal, changes)
    assert cal[SEP][1]["city"] == 102.3
    assert new[SEP] == (day, {"city": 101.4})
    assert new[min(new)] == cal[min(cal)]
    with pytest.raises(ValueError, match="unmatched"):
        replace_month(new, changes)


def row(value, side):
    return {
        "origin": "2015-03-12",
        "reference_month": "2015-01",
        "issued_on": "2015-03-12",
        "target_month": "2015-09",
        "label_ready": "2015-10-23",
        "cities": {
            "a": {
                "forecast_pct": dict.fromkeys(LAYERS, value),
                "forecast_sign": dict.fromkeys(LAYERS, side),
                "observed_pct": 1,
                "observed_sign": 1,
            }
        },
    }


def test_label_only_is_distinct_from_repriced_calls():
    a, b = row(1, 1), row(-1, -1)
    b["cities"]["a"].update(observed_pct=-1, observed_sign=-1)
    z = audit([a], [b])
    assert [z[name]["hits"] for name in ("original", "labels_only", "rebuilt")] == [
        1,
        0,
        1,
    ]
    assert z["layers"]["N"]["signs"] == 1


def test_drift_at_intermediate_stage_fails_even_if_final_score_matches():
    cal = {
        date(2015, i, 1): (date(2015, i + 1, 23), {"a": 101 if i == 9 else 100})
        for i in range(4, 10)
    }
    original = row(1, 1)
    assert score(cal, row(1, 1), original, True) == original
    original["cities"]["a"]["forecast_pct"]["Q"] = 0.5
    with pytest.raises(ValueError, match="Q: original forecast drift"):
        score(cal, row(1, 1), original, True)
