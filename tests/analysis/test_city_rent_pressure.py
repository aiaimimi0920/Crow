import pytest

from scripts.analysis.run_city_rent_pressure import audit, decide, entry, ranks, sources


def test_clocks_and_monthly_definitions():
    reports, data = sources()
    assert len(reports) == 11
    assert list(data) == [
        "2025-04-12",
        "2025-09-12",
        "2025-11-12",
        "2026-02-12",
        "2026-03-12",
    ]
    assert sum(map(len, data.values())) == 115
    for r in reports:
        if r["status"] == "ok":
            with pytest.raises(ValueError, match="release clock"):
                entry({**r, "modified": r["origin"]})
            assert r["public_by"] < r["origin"]
    assert data["2026-03-12"]["北京"]["g_bp"] == 70
    assert data["2026-03-12"]["北京"]["l_bp"] == 120
    assert data["2025-04-12"]["北京"]["l_bp"] == -140


def test_rank_ties_and_partial_month():
    v = {str(i): (0, i) for i in range(22)}
    with pytest.raises(ValueError, match="incomplete"):
        ranks(v)
    v["last"] = (0, 30)
    assert ranks(v)["last"] == {
        "g_bp": 0,
        "l_bp": 30,
        "g_votes": 22,
        "l_votes": 44,
        "possible": 44,
    }


def test_positive_rent_and_relative_pressure():
    f = dict.fromkeys("UQTDZB", -2)

    def call(g=1, l=1, v=23, vol=True):
        r = {"g_bp": g, "l_bp": l, "g_votes": v, "l_votes": 24, "possible": 44}
        p = decide(f, r, {"normalized": vol})["forecast_pct"]
        return [p[k] for k in "BMNX"]

    assert call() == [1, 1, 1, -2]
    assert call(v=22) == [-2, 1, 1, -2]
    assert call(vol=False) == [1, 1, -2, -2]
    assert call(g=0) == call(l=0) == [-2] * 4
    f["D"] = -1
    assert call() == [-2] * 4
    f.update(dict.fromkeys(f, 2))
    assert call() == [2] * 4


def test_no_report_is_not_a_rejection():
    def cell(r, y):
        return {
            **decide(dict.fromkeys("UQTDZB", -2), r, {"normalized": True}),
            "observed_pct": y,
            "observed_sign": y,
        }

    pos = {"g_bp": 1, "l_bp": 1, "g_votes": 1, "l_votes": 2, "possible": 44}
    g = audit([cell(None, 1), cell({**pos, "l_bp": 0}, -1), cell(pos, 1)])
    assert (
        g["missing"]["gained"] == g["rejected"]["lost"] == g["confirmed"]["gained"] == 1
    )
    assert sum(r["n"] for r in g.values()) == 3
