import pytest

from scripts.analysis.run_city_down_alert import measure, pressure, queue, select


def cells(n: int) -> dict:
    return {
        "origin": "2024-01-12",
        "cities": {
            str(k): {
                "unanimous": True,
                "tier": int(k < 2),
                "forecast_pct": {"N": -k - 1, "I": -1},
            }
            for k in range(n)
        },
    }


@pytest.mark.parametrize(("n", "limit"), [(0, 0), (1, 1), (10, 1), (11, 2), (21, 3)])
def test_budget_uses_unanimous_rows_only(n: int, limit: int) -> None:
    w = cells(n)
    v = {k: int(k) for k in w["cities"]}
    w["cities"]["x"] = {"unanimous": False}
    q = queue(w, v, False)
    assert q["capacity"] == limit
    for m, selected in q["selected"].items():
        assert len(selected) == limit and "x" not in selected
        assert sum(q["weights"][m].values()) == pytest.approx(limit)
    assert queue(w, v, True)["capacity"] == int(n > 0)


def test_ties_do_not_depend_on_row_order() -> None:
    s = {"a": 4, "b": 3, "c": 3, "d": 3, "e": 1}
    chosen, weights = select("2024-03-12", s, 2)
    assert (chosen, weights) == select("2024-03-12", dict(reversed(list(s.items()))), 2)
    assert chosen[0] == "a" and weights == {
        "a": 1,
        "b": 1 / 3,
        "c": 1 / 3,
        "d": 1 / 3,
        "e": 0,
    }
    with pytest.raises(ValueError, match="capacity"):
        select("", s, 6)


def test_priority_and_pressure_do_not_need_outcomes() -> None:
    w = cells(3)
    v = {"0": 3, "1": 4, "2": 5}
    q = queue(w, v, False)
    assert (
        q["selected"]["B"] == ["1"]
        and q["selected"]["M"] == ["2"]
        and q["selected"]["N"] == ["0"]
    )
    result = pressure(w, q)["cities"]
    assert (
        result["1"]["forecast_pct"]["B"] == 1 and result["1"]["forecast_pct"]["H"] == -1
    )
    assert (
        result["2"]["forecast_pct"]["B"] == -3
        and result["2"]["forecast_pct"]["M"] == 1.5
    )
    assert w["cities"]["1"]["forecast_pct"] == {"N": -2, "I": -1}
    w["cities"]["1"]["tier"] = -1
    with pytest.raises(ValueError, match="public tier"):
        queue(w, v, False)


def test_episode_starts_and_denominators() -> None:
    ws = []
    qs = []
    for year in (2023, 2024):
        for month in range(1, 13):
            w = cells(
                1
                if year == 2023 and month in (1, 2, 7) or year == 2024 and month == 1
                else 0
            )
            w["origin"] = f"{year}-{month:02d}-12"
            qs.append(queue(w, {"0": 1}, False))
            for c in w["cities"].values():
                c.update(
                    observed_sign=1 if month == 1 else -1,
                    observed_pct=2 if month == 1 else -1,
                )
            ws.append(w)
    r = measure(ws, qs)
    assert r["capacity"] == 4 and r["scores"]["B"]["first"] == 2
    assert (
        r["scores"]["B"]["first_precision"] == 1
        and r["scores"]["B"]["precision"] == 0.5
    )
    assert r["scores"]["B"]["big_recall"] == 1 and r["intervals"][12]["M"] == [0, 0]
