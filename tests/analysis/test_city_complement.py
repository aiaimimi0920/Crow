from datetime import date

import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_complement import audit, combine, schedule, union
from scripts.analysis.city_complement_metrics import decision, improves, summary
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

BASE = date(2021, 6, 1)
FINAL = date(2022, 1, 18)


def fixture():
    return {
        add_months(BASE, i): (
            add_months(BASE, i + 1).replace(day=18),
            dict.fromkeys(TRAIN_CITIES, 99.9 if i < 0 else 100.1),
        )
        for i in range(-4, 7)
    }


@pytest.mark.parametrize(
    ("p", "v", "event", "result"),
    [
        (2, 2, "neither", 2),
        (-1, 2, "pivot_only", -1),
        (2, -1, "vote_only", -1),
        (-1, -1, "both", -1),
    ],
)
def test_union_never_halves_twice(p, v, event, result):
    assert combine(2, p, v) == (event, result)
    assert combine(-2, -p, -v) == (event, -result)
    assert combine(0, 0, 0) == ("neither", 0)
    with pytest.raises(ValueError, match="magnitude"):
        combine(2, -1, 1)


def test_missing_bridge_is_not_an_input_or_a_target():
    cal = fixture()
    del cal[BASE]
    days = schedule(cal, FINAL)
    assert days == {"initial": ["2021-06-12"], "revision": ["2021-06-12"]}
    del cal[add_months(BASE, -1)]
    days = schedule(cal, FINAL)
    assert days == {"initial": ["2021-06-12"], "revision": []}


def test_revision_only_month_never_uses_unavailable_band_or_missing_initial():
    cal = fixture()
    del cal[add_months(BASE, -4)]
    frozen = {"initial": {"windows": []}, "revision": {"windows": []}}
    bands = {k: {} for k in BANDS}
    out = audit(cal, frozen, FINAL, bands)
    assert out["initial_months"] == 0 and out["revision_months"] == 1
    r = out["revision_only"][0]
    assert (r["origin"], r["issued_on"]) == ("2021-06-12", "2021-06-18")
    assert not r["size_ready"] and r["target_month"] == "2021-12"
    assert all(c["observed_pct"] > 0 for c in r["cities"].values())
    assert audit(cal, frozen, FINAL.replace(day=17), bands)["revision_only"] == []
    assert len(audit(cal, frozen, FINAL)["revision_only"]) == 1


@pytest.mark.parametrize("i", [-3, -2, 1, 2, 3, 4, 5, 6])
def test_no_interpolation_through_input_or_target_holes(i):
    cal = fixture()
    del cal[add_months(BASE, i)]
    assert "2021-06-12" not in schedule(cal, FINAL)["revision"]


def test_actual_acquisition_cannot_be_substituted_by_old_release_day():
    strict = {k: (FINAL, v) for k, (_, v) in fixture().items()}
    assert schedule(strict, FINAL) == {"initial": [], "revision": []}
    with pytest.raises(ValueError, match="paired"):
        audit(
            fixture(), {"initial": {"windows": []}, "revision": {"windows": []}}, FINAL
        )


def window():
    return {
        "origin": "2021-06-12",
        "issued_on": "2021-06-12",
        "last_observation": "2021-04",
        "target_month": "2021-12",
        "size_ready": True,
        "cities": {
            k: {
                "forecast_pct": {"initial": 2, "pivot": p, "candidate": v},
                "observed_pct": -1 if i else 1,
                "observed_sign": -1 if i else 1,
            }
            for i, (k, (p, v)) in enumerate(
                zip(TRAIN_CITIES, [(2, 2), (-1, 2), (2, -1), (-1, -1)], strict=True)
            )
        },
    }


def test_partition_controls_coverage_and_no_forward_truth():
    w = window()
    result = summary([union(w)], blocks=False)
    assert result["overall"]["candidate"]["hits"] == 4
    assert all(c["n"] == 1 for c in result["events"].values())
    assert improves(result["overall"], "pivot") and improves(result["overall"], "vote")
    assert result["overall"]["against"]["initial"]["net"] == 3
    panels = {
        "initial": {"all": result, "recent": result},
        "revision": {"all": result, "recent": result},
    }
    assert not decision(panels)["eligible_for_independent_validation"]
    with pytest.raises(ValueError, match="truth"):
        union(w, forward=True)
    w["size_ready"] = False
    with pytest.raises(ValueError, match="before release"):
        union(w)


def test_paired_zero_effect_keeps_exact_zero_interval():
    rows = [
        {**union(window()), "origin": str(add_months(BASE.replace(day=12), i))}
        for i in range(24)
    ]
    for w in rows:
        for c in w["cities"].values():
            for f in ("forecast_sign", "forecast_pct"):
                c[f]["vote"] = c[f]["candidate"]
    result = summary(rows)
    for size in (12, 24):
        bands = result["intervals"][size]
        assert bands["vote"]["hit_delta_pp"] == [0, 0]
        assert bands["initial"]["hit_delta_pp"] == [75, 75]
