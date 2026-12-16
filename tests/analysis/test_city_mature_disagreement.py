import pytest

from scripts.analysis.run_city_mature_disagreement import (
    ceiling,
    route,
    schedule,
    votes,
)


def cell(y: int) -> dict:
    signs = dict.fromkeys("UQTDZXBN", -1)
    signs["U"] = 1
    return {"forecast_sign": signs, "forecast_pct": signs, "observed_sign": y}


def test_drop_one_and_tied_period() -> None:
    scores = votes({1: [1, -1], 5: [1, 1], 7: [1]})
    assert scores == {"periods": 2, "balance": 1, "rows": 5, "raw": 3}
    f = route(cell(1), scores)["forecast_pct"]
    assert f["B"] == -1 and f["M"] == 0.5
    assert route(cell(-1), votes({1: [1], 7: [1]}))["forecast_pct"]["B"] == 0.5


def test_other_panel_strictly_mature_only() -> None:
    own = {
        "origin": "2022-01-12",
        "issued_on": "2022-01-12",
        "reference_month": "2021-11",
        "cities": {"a": cell(-1)},
    }

    def past(t: str, target: str, ready: str) -> dict:
        return {
            "origin": t,
            "target_month": target,
            "label_ready": ready,
            "cities": {"b": cell(1)},
        }

    history = [
        past("2020-12-12", "2021-06", "2021-07-12"),
        past("2021-06-12", "2021-12", "2022-01-12"),
    ]
    data = {
        "target": {"initial": {"windows": [own]}},
        "other": {"initial": {"windows": history}},
    }

    def call() -> dict:
        return next(iter(schedule(data, "target", "initial").values()))

    assert call()["history"]["rows"] == 1
    history[1]["label_ready"] = "2022-01-11"
    assert call()["forecast_pct"]["B"] == 0.5
    history[0]["cities"] = {"a": cell(1)}
    with pytest.raises(ValueError, match="overlapping"):
        call()


def test_oracle_not_rowwise() -> None:
    calls = [
        {**route(cell(y), votes({})), "observed_sign": y, "observed_pct": y}
        for y in (1, 1, -1)
    ]
    info = ceiling(calls)
    assert info["oracle_net"] == 1 and info["up"]["available"] == 2
    assert info["up"]["fixed"] == 0
