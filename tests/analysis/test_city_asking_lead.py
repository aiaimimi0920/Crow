import pytest

from scripts.analysis.run_city_asking_lead import decide, entry, sources


def test_clocks_and_missing_rent():
    reports, data = sources()
    assert len(data) == 10
    assert sum(r["public_by"] is None for r in reports) == 9
    assert "2025-02-12" not in data
    assert data["2023-02-12"]["宜昌"] == (-9, None)
    assert data["2023-02-12"]["北京"] == (2, -36)
    assert data["2025-03-12"]["成都"][0] == 8
    for r in reports:
        if r["status"] == "ok":
            with pytest.raises(ValueError, match="release clock"):
                entry({**r, "modified": r["origin"]})
            with pytest.raises(ValueError, match="missing directory"):
                entry({**r, "listed": ""})


@pytest.mark.parametrize("s", [-1, 1])
def test_primary_and_controls(s):
    f = dict.fromkeys("UQTDZB", s * 2)

    def call(quote, official=-1):
        p = decide(f, quote, official * s)["forecast_pct"]
        return [s * p[k] for k in "BMNX"]

    assert call((-s, -s)) == [-1, -1, -1, 2]
    assert call((-s, None)) == call((-s, 0)) == [2, -1, -1, 2]
    assert call((-s, -s), 0) == [-1, -1, 2, 2]
    assert call(None) == call((0, -s)) == [2] * 4
    f["D"] = s
    assert call((-s, -s)) == [2] * 4
