from datetime import date

import pytest

from scripts.analysis.city_expectations import apply, compare, predict, signal, stable


def row(stamp, up):
    return {
        "published_at": stamp,
        "input_available_at": "2026-12-13T00:10:00+08:00",
        "tenths_pct": {"up": up, "down": 163},
    }


def surveys():
    return {
        "2024Q3": row("2025-03-21T19:00:05+08:00", 103),
        "2024Q4": row("2025-03-21T19:02:03+08:00", 125),
    }


def test_late_quarter_cannot_serve_outdated_period_or_earlier_day():
    data = surveys()
    for d in ("2025-01-12", "2025-03-21", "2025-04-01"):
        assert signal(data, date.fromisoformat(d), "publication_proxy") is None
    s = signal(data, date(2025, 3, 22), "publication_proxy")
    assert s == {
        "survey": "2024Q4",
        "previous": "2024Q3",
        "available_day": "2025-03-21",
        "balance_tenths": -38,
        "change_tenths": 22,
    }
    assert signal(data, date(2025, 3, 22), "retrieval") is None
    del data["2024Q3"]
    assert signal(data, date(2025, 3, 22), "publication_proxy") is None


def test_timezones_and_missing_timestamps():
    data = surveys()
    data["2024Q4"]["published_at"] = "2025-03-21T16:01:00Z"
    assert signal(data, date(2025, 3, 22), "publication_proxy") is None
    data["2024Q4"]["published_at"] = "2025-03-21"
    with pytest.raises(ValueError, match="timezone"):
        signal(data, date(2025, 3, 22), "publication_proxy")


@pytest.mark.parametrize(
    "event,p,v,u,delta,result",
    [
        ("neither", 2, 2, 2, -5, 2),
        ("both", -1, -1, -1, 4, -1),
        ("vote_only", 2, -1, -1, 6, -1),
        ("pivot_only", -1, 2, -1, 1, 2),
        ("pivot_only", -1, 2, -1, -1, -1),
        ("pivot_only", -1, 2, -1, 0, -1),
        ("pivot_only", -1, 2, -1, None, -1),
    ],
)
def test_only_contradicted_pivot_is_vetoed(event, p, v, u, delta, result):
    for sign in (-1, 1):
        f = {
            "initial": 2 * sign,
            "pivot": p * sign,
            "vote": v * sign,
            "candidate": u * sign,
        }
        s = None if delta is None else {"change_tenths": delta * sign}
        new = predict(f, event, s)
        assert new["forecast_pct"]["candidate"] == result * sign
        assert new["forecast_pct"]["union"] == u * sign
        assert new["veto"] == (result != u)


def test_no_outcome_dependency_and_forward_truth_guard():
    f = {"initial": 2, "pivot": -1, "vote": 2, "candidate": -1}
    c = {
        "event": "pivot_only",
        "forecast_pct": f,
        "observed_sign": 1,
        "observed_pct": 2,
    }
    w = {"origin": "2025-03-12", "issued_on": "2025-03-22", "cities": {"北京": c}}
    first = apply(w, surveys(), "publication_proxy")["cities"]["北京"]
    c.update(observed_sign=-1, observed_pct=-3)
    second = apply(w, surveys(), "publication_proxy")["cities"]["北京"]
    assert first["forecast_pct"] == second["forecast_pct"]
    with pytest.raises(ValueError, match="forward"):
        apply(w, surveys(), "retrieval", forward=True)
    assert stable(compare([first]), "union")
    assert not stable(compare([second]), "union")
    assert not stable(compare([]), "union")


def test_refuse_wrong_prior_event():
    with pytest.raises(ValueError, match="prior"):
        predict({"initial": 2, "pivot": -1, "vote": 2, "candidate": -1}, "both", None)
