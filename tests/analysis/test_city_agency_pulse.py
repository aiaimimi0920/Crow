import pytest

from scripts.analysis.run_city_agency_pulse import (
    alerts,
    audit,
    decide,
    entry,
    midranks,
    sources,
)


def test_clocks_and_changed_columns():
    reports, data, actuals = sources()
    assert len(data) == 8
    assert "2025-10-12" not in data
    assert sum(r["status"] == "duplicate" for r in reports) == 2
    for r in reports:
        if r["status"] == "ok":
            with pytest.raises(ValueError, match="release clock"):
                entry({**r, "modified": r["origin"]}, set())
    assert data["2025-09-12"]["北京"]["estimate"] == 15654
    assert data["2026-03-12"]["北京"] == {
        "index": 3137,
        "previous": 15087,
        "estimate": 7627,
        "ratio": 7627 * 31 / (15087 * 28),
    }
    check = audit(data, actuals)
    assert check["all"]["n"] == 68
    assert "2026-03-12" not in check["months"]
    first = next(
        r for r in check["pairs"] if r["city"] == "北京" and r["origin"] == "2025-09-12"
    )
    assert first["actual"] == 14969
    assert first["later_report"].startswith("AP20251021")
    assert data["2026-02-12"]["武汉"]["index"] == 5666


def test_strict_joint_threshold_and_partial_sources():
    f = dict.fromkeys("UQTDZB", -2)

    def call(**kw):
        p = decide(f, kw, None)["forecast_pct"]
        return [p[k] for k in "BMNX"]

    assert call(index=5001, ratio=1.1) == [1, 1, 1, -2]
    assert call(index=5000, ratio=1.1) == call(ratio=1.1) == [-2, -2, 1, -2]
    assert call(index=5001, ratio=1) == call(index=5001) == [-2, 1, -2, -2]
    f["D"] = -1
    assert call(index=5001, ratio=1.1) == call() == [-2] * 4


def test_equal_budget_and_exclusions():
    assert midranks([1, 1, 2]) == [-1, -1, 2]
    cells = {
        str(i): {
            **decide(dict.fromkeys("UQTDZB", -2), {"index": 10, "ratio": 1}, i),
            "observed_sign": 1 if i == 0 else -1,
        }
        for i in range(6)
    }
    r = alerts([{"cities": cells}], ("index", "ratio"), ())
    assert r["budget"] == 5 and r["missed"] == 1
    assert r["ranks"]["signal"]["hits"] == pytest.approx(5 / 6)
    assert r["ranks"]["trailing"]["hits"] == 0
    assert (
        alerts([{"cities": cells}], ("index",), ("0",))["ranks"]["signal"]["auc"]
        is None
    )
