from datetime import date

import pytest

from scripts.analysis.city_resale_flatbase import (
    consistent,
    decide,
    endpoint,
    levels,
    replay,
    study,
)
from scripts.analysis.city_resale_flatbase_source import CITIES, CSV, decode, select


def fixture(values):
    days = [date(2012, i, 1) for i in range(1, len(values) + 1)]
    table = {t: (t.replace(month=t.month + 1), {"x": 1000}) for t in days}
    fixed = {
        str(t)[:7]: (2010, str(table[t][0]), {"x": v})
        for t, v in zip(days, values, strict=True)
    }
    return days, table, fixed


def test_weak_and_incompatible_changes_are_not_confirmation():
    days, table, fixed = fixture([1000, 1000, 1000, 1001])

    def action():
        return decide(table, fixed, "x", days[-1], "2012-05-01", -1)["forecast_pct"]

    f = action()
    assert f["P"] == f["A"] == f["W"] == 0 and f["C"] == 0.1 and f["V"] == -1
    fixed["2012-04"][2]["x"] = 1002
    assert action()["P"] == 0.2 and action()["A"] == 0
    fixed["2012-03"][2]["x"] = 1001
    assert action()["A"] == 0.2 and action()["V"] == 0
    assert consistent(1000, 1001, [1000]) and not consistent(1000, 1002, [1000])


def test_unpublished_mixed_and_missing_bases():
    days, _, fixed = fixture([1000, 1000, 1000, 1000])
    with pytest.raises(ValueError, match="unpublished"):
        levels(fixed, "x", days, "2012-04-30")
    fixed["2012-03"] = (2015, "2012-04-01", {"x": 1000})
    assert levels(fixed, "x", days, "2012-05-01") is None
    del fixed["2012-03"]
    assert levels(fixed, "x", days, "2012-05-01") is None


def test_audit_never_substitutes_label():
    days, table, fixed = fixture([1000] * 6 + [1020])
    y, audit = endpoint(table, fixed, "x", days[0], "2012-01-12")
    assert y == 0 and not audit["consistent"] and audit["sign"] == 1
    with pytest.raises(ValueError, match="overlaps"):
        endpoint(table, fixed, "x", days[0], "2012-03-01")


def test_replay_preserves_original_evidence_when_comparing_vetoes():
    _, table, fixed = fixture([1000, 1000, 1001, 1002] + [1002] * 7)
    old = {
        "city": "x",
        "origin": "2012-05-12",
        "issued_on": "2012-05-16",
        "reference_month": "2012-04",
        "forecast_pct": {"L": 0, "P": -0.4},
        "observed_pct": 0,
        "observed_sign": 0,
        "evidence": {"main": [-8, -6, -4], "peers": [-7, -5, -3]},
    }
    z = study(replay([old], table, fixed))
    assert z["ledger"][0]["evidence"] == old["evidence"]
    assert z["fills"]["P"]["lost"] == 1
    assert z["inputs"]["veto_strict"] == 1


def test_paired_source_rejects_wrong_monthly_anchor():
    rows = [
        [CITIES[j], "100", "104", "105", CITIES[j + 1], "100", "101", "98"]
        for j in range(0, len(CITIES), 2)
    ]
    anchor = dict.fromkeys(CITIES, 1000)
    assert select(rows, False, anchor)[CITIES[1]] == 980
    anchor[CITIES[1]] = 999
    with pytest.raises(ValueError, match="mismatch"):
        select(rows, False, anchor)


def test_month_matches_manifest(monkeypatch):
    header, first = CSV.read_bytes().splitlines()[:2]
    m, at, available, h1, h2 = first.decode().split(",")[:5]
    src = {
        "observation_month": m,
        "public_by_day": at,
        "input_available_at": available,
        "evidence": [{"sha256": h1}, {"sha256": h2}],
    }
    monkeypatch.setattr(
        "scripts.analysis.city_resale_flatbase_source.manifest", lambda: [src]
    )
    raw = header + b"\n" + first
    assert len(decode(raw)[m][2]) == 48
    with pytest.raises(ValueError, match="metadata"):
        decode(raw.replace(b"2011-06,", b"2011-05,", 1))
