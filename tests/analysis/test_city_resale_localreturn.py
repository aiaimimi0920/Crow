import pytest

from scripts.analysis.city_resale_localreturn import decide, replay


@pytest.mark.parametrize("side", [1, -1])
def test_local_source_is_direction_symmetric(side):
    f = {"N": side, "D": side, "B": -side / 2}
    for old, new, blocked in [
        (1, 1, "BHR"),
        (-1, 1, "CR"),
        (-1, -1, "YH"),
        (1, -1, "P"),
    ]:
        p, cell = decide(f, old * side, new * side, side)
        assert cell == blocked[0]
        assert p["A"] == f["B"]
        assert {k for k in "BCYPHR" if p[k] == side} == set(blocked)
    with pytest.raises(ValueError, match="unclassified"):
        decide(f, 0, side, side)


def test_trigger_uses_previous_local_not_previous_overlay(monkeypatch):
    from scripts.analysis import city_resale_localreturn as m

    def cell(n, b, source):
        return {
            "source_pair": source,
            "forecast_sign": {"N": n},
            "forecast_pct": {"N": n, "U": -1, "B": b, "D": n},
        }

    rows = [
        {"origin": "a", "cities": {"x": cell(-1, -1, None)}},
        {"origin": "b", "cities": {"x": cell(1, -0.5, "fund")}},
    ]
    monkeypatch.setattr(m.union, "replay", lambda *args: rows)
    monkeypatch.setattr(m, "snapshot", lambda cal, t, ids: {"x": (t, -1)})
    out = replay([], {"a": 1, "b": 1}, (None, (({}, {}), None)), {"x": 0}, set())
    assert out[0]["cities"]["x"]["cell"] is None
    c = out[1]["cities"]["x"]
    assert c["cell"] == "B" and c["forecast_pct"]["B"] == 1
