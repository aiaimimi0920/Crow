from datetime import date

import pytest

from scripts.analysis.run_city_shenzhen_listings import (
    corroborate,
    decide,
    effect,
    indicators,
    snapshot,
)


def test_published_before_origin_latest_only() -> None:
    at = date(2025, 5, 12)

    def row(day: str, pub: str, units: int, kind: str = "direct") -> dict:
        return {"day": day, "public_by_day": pub, "units": units, "verification": kind}

    rows = [row("2025-04-20", "2025-04-21", 10), row("2025-05-08", "2025-05-12", 30)]
    assert snapshot(rows, at) is None
    rows.extend(
        [
            row("2025-04-21", "2025-04-25", 20),
            row("2025-05-05", "2025-05-09", 11, "indexed"),
            row("2025-05-05", "2025-05-11", 13, "indexed"),
        ]
    )
    assert snapshot(rows, at) == {"day": "2025-05-05", "age": 7, "low": 11, "high": 13}
    assert snapshot(rows, at, True) == {
        "day": "2025-04-21",
        "age": 21,
        "low": 20,
        "high": 20,
    }


def test_rate_and_common_support() -> None:
    a = {"low": 10, "high": 12, "age": 8}
    b = {"low": 8, "high": 9, "age": 1}
    q = {"before": [95, 100, 10], "after": [55, 75, 5], "normalized": True}
    v = indicators(a, b, q)
    assert v["both"] and not v["fresh"] and v["pressure"]
    assert indicators(a, None, q)["volume"] and not indicators(a, None, q)["matched"]
    assert not indicators(a, {**b, "high": 10}, q)["both"]
    assert not indicators(a, {**b, "high": 11}, q)["pressure"]
    assert indicators(a, b, None)["stock"]


def test_consensus_and_overlap() -> None:
    f = dict.fromkeys("UQTDZB", -2)
    c = {"forecast_pct": {**f, "X": -2, "N": -2}, "eligible": False}
    info = {"votes": {"both": True, "pressure": True}}
    assert decide(f, c, info)["forecast_pct"]["B"] == -2
    new = decide(f, {**c, "eligible": True}, info)
    assert new["forecast_pct"]["B"] == 1
    ws: list[dict] = [
        {
            "origin": str(i),
            "cities": {"深圳": {**new, "observed_pct": 1, "observed_sign": 1}},
        }
        for i in range(7)
    ]
    assert effect(ws, "both")["drop_best"] == 0
    for w in ws[1:-1]:
        w["cities"]["深圳"]["eligible"] = False
    assert effect(ws, "both")["drop_best"] == 1


def test_supplement_never_backdates_or_changes_original() -> None:
    key = date(2024, 1, 1)
    old = {
        key: [
            {"verification": "indexed", "units": "4147", "public_by_day": "2024-02-02"}
        ]
    }
    row = {
        "observation_month": "2024-01",
        "units": "4147",
        "verification": "direct",
        "sha256": "a" * 64,
        "public_by_day": "2024-02-08",
        "checked_on": "2026-12-13",
    }
    merged = corroborate(old, [row])
    assert len(old[key]) == 1 and merged[key][1]["public_by_day"] == "2024-02-08"
    with pytest.raises(ValueError, match="unmatched"):
        corroborate(old, [{**row, "units": "4146"}])
