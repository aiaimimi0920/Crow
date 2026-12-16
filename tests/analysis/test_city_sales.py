from datetime import date

import pytest

from scripts.analysis.city_sales import calendar, forecast, project, score, signal
from scripts.analysis.city_sales_metrics import exclusions


def example():
    return [
        {
            "observation_month": "2021-" + month,
            "public_by_day": "2021-" + stamp,
            "input_available_at": "2026-12-13T01:00:00+08:00",
            "retrieved_at": "2026-12-12T15:00:00Z",
            "residential_yoy_tenths": area,
            "mortgage_yoy_tenths": loan,
        }
        for month, stamp, area, loan in [
            ("02", "03-15", -110, -45),
            ("03", "04-11", -108, -43),
            ("04", "05-12", -120, -42),
        ]
    ]


def test_no_same_day_external_signal_or_real_clock_backdating():
    rows = example()
    cal = calendar(rows, "publication_proxy")
    assert signal(cal, date(2021, 3, 15))["status"] == "unseen"
    assert signal(cal, date(2021, 4, 11))["status"] == "year_start"
    s = signal(cal, date(2021, 5, 12))
    assert s == {
        "status": "improving",
        "latest": "2021-03",
        "dependencies": ["2021-02", "2021-03"],
        "ready_on": "2021-04-11",
        "delta_tenths": [2, 2],
    }
    assert signal(cal, date(2021, 5, 13))["status"] == "other"
    assert signal(calendar(rows, "retrieval"), date(2021, 5, 12))["status"] == "unseen"
    assert signal(cal, date(2021, 7, 12))["status"] == "stale"


def test_no_skips_across_missing_reports_or_scope_changes():
    rows = example()
    assert (
        signal(calendar(rows[1:], "publication_proxy"), date(2021, 5, 12))["status"]
        == "missing_prior"
    )
    for r in rows:
        for field in ("observation_month", "public_by_day"):
            r[field] = r[field].replace("2021", "2023")
    assert (
        signal(calendar(rows, "publication_proxy"), date(2023, 5, 13))["status"]
        == "scope_break"
    )


@pytest.mark.parametrize("field", ["residential_yoy_tenths", "mortgage_yoy_tenths"])
def test_both_must_survive_one_tenth_rounding(field):
    rows = example()
    rows[1][field] -= 1
    assert (
        signal(calendar(rows, "publication_proxy"), date(2021, 5, 12))["status"]
        == "other"
    )
    rows[1][field] = True
    with pytest.raises(ValueError):
        calendar(rows, "publication_proxy")


@pytest.mark.parametrize(
    "change",
    [
        {"observation_month": "2021-01"},
        {"public_by_day": "2021-02-12"},
        {"input_available_at": "2026-12-10T12:00:00Z"},
        {"retrieved_at": "2021-03-15"},
    ],
)
def test_invalid_timing(change):
    rows = example()
    rows[0].update(change)
    with pytest.raises(ValueError):
        calendar(rows, "publication_proxy")
    with pytest.raises(ValueError):
        calendar([example()[0]] * 2, "publication_proxy")


def values():
    return {"initial": -2, "pivot": -2, "vote": -2, "union": -2, "recency": -1}


def test_never_reverses_non_candidates_or_missing_signals():
    assert forecast(values(), "improving")["forecast_pct"]["candidate"] == 1
    assert forecast(values(), "stale")["event"] == "unavailable"
    assert forecast(values(), "other")["event"] == "unconfirmed"
    for delta in ({"recency": -2}, {"pivot": 1, "union": 1}, {"vote": 1, "union": 1}):
        assert forecast({**values(), **delta}, "improving")["event"] == "ineligible"
    assert (
        forecast({k: -v for k, v in values().items()}, "improving")["forecast_pct"][
            "candidate"
        ]
        == 2
    )
    with pytest.raises(ValueError, match="union"):
        forecast({**values(), "union": 1}, "improving")


def test_labels_do_not_participate_in_projection_and_future_evidence_does_not_change_earlier_call():
    rows = example()
    w = {
        "origin": "2021-05-12",
        "issued_on": "2021-05-12",
        "last_observation": "2021-03",
        "target_month": "2021-11",
        "cities": {"武汉": {"forecast_pct": values()}},
    }
    pre = project(w, "initial", calendar(rows[:2], "publication_proxy"))
    assert pre["cities"]["武汉"]["event"] == "alert"
    w["cities"]["武汉"].update(observed_pct=-1, observed_sign=-1)
    w["label_ready"] = "2021-12-15"
    cal = calendar(rows, "publication_proxy")
    assert project(w, "initial", cal) == pre
    assert score(w, "initial", cal)["cities"]["武汉"]["observed_pct"] == -1
    with pytest.raises(ValueError, match="calendar"):
        project(w, "revision", cal)
    w.update(issued_on="2021-05-14", last_observation="2021-04")
    assert project(w, "revision", cal)["cities"]["武汉"]["event"] == "unconfirmed"


def test_exclusion_removes_both_uses_of_intermediate_release():
    def window(months):
        return {
            "signal": {"dependencies": months},
            "cities": {
                "北京": {
                    "forecast_sign": {"candidate": 1, "union": -1},
                    "observed_sign": 1,
                }
            },
        }

    assert exclusions([window(["03", "04"]), window(["04", "05"])]) == {
        "03": 1,
        "04": 0,
        "05": 1,
    }
