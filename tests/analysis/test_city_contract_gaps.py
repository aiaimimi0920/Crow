from datetime import date

import pytest

from scripts.analysis.run_city_contract_gaps import project, supplement


def test_supplement_does_not_replace_signed_months() -> None:
    m = date(2024, 9, 1)
    r = {
        "observation_month": "2024-09",
        "public_by_day": "2024-10-28",
        "verification": "indexed",
        "kind": "signed",
        "units": "13274",
    }
    parts = {**r, "kind": "parts", "verification": "direct", "units": "14349"}
    assert supplement({}, [r, parts], "direct") == {}
    assert supplement({}, [r, parts], "signed")[m] == [r]
    assert supplement({}, [r, parts], "range")[m] == [r, parts]
    assert supplement({}, [r, parts], "split")[m] == [parts]
    with pytest.raises(ValueError):
        supplement({m: [r]}, [r], "signed")
    with pytest.raises(ValueError):
        supplement({}, [{**parts, "units": "14348"}], "split")


def test_newer_window_cannot_backfill_earlier_publication() -> None:
    records = {
        date(2024, j, 1): [{"public_by_day": "2024-10-11", "units": 100 * j}]
        for j in range(4, 11)
    }
    records[date(2024, 10, 1)][0]["public_by_day"] = "2024-11-12"
    cell = {
        "eligible": True,
        "local": {"units": None, "loan": {"state": "gap"}},
        "forecast_pct": {"N": -2},
        "observed_sign": 1,
        "observed_pct": 1.5,
    }
    w = {"origin": "2024-11-12", "issued_on": "2024-11-12", "cities": {"北京": cell}}
    data = {"北京": records}
    pred = project(w, "北京", data, False)["forecast_pct"]
    assert pred["volume"] == 1 and pred["latest"] == pred["M"] == -2
    w["issued_on"] = "2024-11-15"
    assert project(w, "北京", data, False)["forecast_pct"]["latest"] == 1
