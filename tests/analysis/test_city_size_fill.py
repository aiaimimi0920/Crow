from copy import deepcopy
from datetime import date

import pytest

from scripts.analysis.city_complement import union
from scripts.analysis.city_size_fill import (
    incremental,
    replicated,
    size_ledger,
    size_window,
)
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


def series():
    start = date(2017, 1, 1)
    return {
        add_months(start, i): (
            add_months(start, i + 1).replace(day=18),
            dict.fromkeys(TRAIN_CITIES, 99.0 if i == 2 else 101.0),
        )
        for i in range(11)
    }


def empty():
    return {s: {"windows": []} for s in ("initial", "revision")}


def test_only_new_observations_not_previously_released_revisions():
    data = series()
    first = size_ledger(data, empty(), [])
    assert first["initial"]["added"]["months"] == 1
    assert first["revision"]["added"]["months"] == 2
    extra, same = first["revision"]["windows"]
    assert extra["origin"] == "2017-04-12" and same["origin"] == "2017-05-12"
    second = size_ledger(data, empty(), [extra])
    assert second["revision"]["added"]["months"] == 1
    assert not second["revision"]["windows"][0]["new"]
    with pytest.raises(ValueError, match="duplicate"):
        size_ledger(data, empty(), [extra, extra])


@pytest.mark.parametrize("field", ["issued_on", "observed_pct", "votes"])
def test_verify_released_ledger(field):
    data = series()
    row = size_window(data, "2017-04-12", "revision", None)
    if field == "issued_on":
        row[field] = row["origin"]
    else:
        row["cities"]["北京"][field] = -999
    with pytest.raises(ValueError):
        size_ledger(data, empty(), [row])


def test_late_labels_and_inputs():
    data = series()
    data[max(data)] = (date(2026, 12, 13), data[max(data)][1])
    assert size_ledger(data, empty(), [])["initial"]["windows"] == []
    data[date(2017, 3, 1)] = (date(2017, 5, 13), dict.fromkeys(TRAIN_CITIES, 99.0))
    with pytest.raises(ValueError, match="unavailable"):
        size_window(data, "2017-05-12", "initial", None)


def test_targets_never_change_estimates_or_votes():
    data = series()
    old = size_window(data, "2017-05-12", "initial", None)
    for m in data:
        if m.month > 3:
            data[m] = data[m][0], dict.fromkeys(TRAIN_CITIES, 95.0)
    other = size_window(data, "2017-05-12", "initial", None)
    for k, c in other["cities"].items():
        assert c["forecast_pct"] == old["cities"][k]["forecast_pct"]
        assert c["votes"] == 3 and c["forecast_sign"]["candidate"] == -1
        assert c["observed_sign"] != old["cities"][k]["observed_sign"]


def market(ready):
    return union(
        {
            "origin": "2017-05-12",
            "issued_on": "2017-05-12",
            "last_observation": "2017-03",
            "target_month": "2017-11",
            "size_ready": ready,
            "cities": {
                k: {
                    "forecast_pct": {
                        "initial": 2,
                        "pivot": -1 if i == 1 else 2,
                        "candidate": -1 if ready and i < 2 else 2,
                    },
                    "observed_sign": -1,
                    "observed_pct": -3,
                }
                for i, k in enumerate(TRAIN_CITIES)
            },
        }
    )


def test_total_includes_unchanged_cities_but_counts_overlap_only_once():
    rows = incremental([market(False)], [market(True)])
    assert rows["vote"]["n"] == rows["candidate"]["n"] == 4
    assert rows["vote"]["net"] == 2 and rows["candidate"]["net"] == 1
    assert replicated("initial", rows["candidate"])
    assert not replicated("revision", incremental([], [])["vote"])
    tie = {**rows["vote"], "net": 0}
    assert replicated("revision", tie) and not replicated("initial", tie)
    assert not replicated("revision", {**tie, "mae_delta_pp": 0.001})
    assert not replicated("initial", {**rows["vote"], "after": {"directional_n": 3}})


@pytest.mark.parametrize("field", ["direction", "truth", "origin", "ready"])
def test_reject_ledger_drift(field):
    old, new = market(False), market(True)
    if field == "direction":
        old["cities"]["宜昌"]["forecast_sign"]["vote"] = -1
    elif field == "truth":
        new["cities"]["宜昌"]["observed_pct"] = -4
    elif field == "origin":
        new["origin"] = "2017-06-12"
    else:
        old = deepcopy(new)
        old["cities"]["宜昌"]["event"] = "both"
    with pytest.raises(ValueError):
        incremental([old], [new])
