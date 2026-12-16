"""An older edition can replace missing information, never a conflicting vote."""

import pytest

from scripts.analysis.city_resale_close import apply, select
from scripts.analysis.city_resale_close_source import cutoff, newest
from scripts.analysis.city_resale_pulse_source import FIELDS


def test_december_rollover_and_directory_choice():
    assert cutoff("2017-12-29") == "2018-01-12"
    items = [
        {"title": "周刊", "publishDate": "2017-12-" + s, "infoCode": s}
        for s in ("11", "12", "27")
    ]
    assert newest(items) == items[2:]


def test_exact_release_day_is_excluded():
    r = {
        **dict.fromkeys(
            ("visible", "date", "linked", "issued", "created", "modified"), "2017-12-22"
        ),
        "status": "candidate",
        "month": 12,
        "rows": {"北京": []},
    }
    data = {"fields": FIELDS, "reports": [r]}
    assert list(select(data)) == ["2018-01"]
    r["linked"] = "2018-01-12"
    with pytest.raises(ValueError, match="late"):
        select(data)


def test_merge_rules_separate_missing_from_disagreement():
    ticks = [1010] + [1000] * 11
    v = (-500, None)
    a = apply(2, ticks, 0, (10, None), v, None)
    assert a["B"] == a["E"] == -1
    assert a["D"] == a["A"] == a["F"] == 2
    assert apply(2, ticks, 0, None, v, None)["F"] == -1
    assert apply(2, ticks, 0, v, v, None)["A"] == -1
    assert apply(2, ticks, 0, None, None, v)["P"] == -1


def test_union_survives_projection_with_a_distinct_local_call():
    from scripts.analysis.city_fold_harness import project

    p = apply(2, [1010] + [1000] * 11, 0, None, (-500, None), None)
    cell = project({"forecast_pct": {"U": 4}}, p)
    assert cell["forecast_pct"]["U"] == 4
    assert all(cell["forecast_pct"][k] == v for k, v in p.items())
