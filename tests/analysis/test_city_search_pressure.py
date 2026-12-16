import pytest

from scripts.analysis.run_city_search_pressure import (
    decide,
    discrimination,
    entry,
    ranks,
    sources,
)


def test_catalog_clock_excludes_late_or_unreadable_reports():
    reports, data = sources()
    assert len(reports) == 12 and len(data) == 8
    for r in reports:
        assert (r["origin"] in data) == (r["status"] == "ok")
        if r["status"] == "ok":
            with pytest.raises(ValueError, match="release clock"):
                entry({**r, "modified": r["origin"]})
    assert data["2026-03-12"]["北京"]["g_bp"] == 2
    assert data["2026-03-12"]["北京"]["l_bp"] == -908


def test_minimum_and_ties_exclude_self():
    panel = {str(i): (0, i) for i in range(31)}
    assert not ranks(panel)
    panel["last"] = (0, 99)
    row = ranks(panel)["last"]
    assert row["possible"] == 62 and row["g_votes"] == 31 and row["l_votes"] == 62


@pytest.mark.parametrize("s", [-1, 1])
def test_absolute_and_relative_eligibility(s):
    f = dict.fromkeys("UQTDZB", s * 2)

    def call(g, l, delta):
        r = {
            "possible": 64,
            "g_votes": 32 - s * delta,
            "l_votes": 32 - s * 16,
            "g_bp": -s * g,
            "l_bp": -s * l,
        }
        p = decide(f, r)["forecast_pct"]
        return [s * p[k] for k in "BMNX"]

    assert call(1, 1, 16) == [-1, -1, -1, 2]
    assert call(0, 1, 16) == [2, 2, -1, 2]
    assert call(1, 1, 15) == [2, -1, 2, 2]
    assert decide(f, None)["forecast_pct"]["B"] == 2 * s
    f["D"] = s
    assert call(1, 1, 16) == [2] * 4


def test_pairs_within_month_only_and_exclude_missing_or_predicted_up():
    def cell(y, v, x=-1):
        return {
            "pressure": {"g_votes": v, "l_votes": 0} if v is not None else None,
            "forecast_sign": {"X": x},
            "observed_sign": y,
        }

    ws = [
        {
            "origin": "a",
            "cities": {
                "a": cell(1, 2),
                "b": cell(-1, 2),
                "c": cell(1, 1, 1),
                "d": cell(-1, None),
            },
        },
        {
            "origin": "b",
            "cities": {"a": cell(1, 3), "b": cell(-1, 1), "c": cell(-1, 2)},
        },
        {"origin": "c", "cities": {"a": cell(-1, 1)}},
    ]
    result = discrimination(ws)
    assert result["months"] == 2 and result["pairs"] == 3
    assert result["equal_month"] == 0.75 and result["pooled"] == 5 / 6
    assert discrimination(ws[-1:])["pooled"] is None
