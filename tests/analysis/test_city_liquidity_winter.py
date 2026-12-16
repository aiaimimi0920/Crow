from scripts.analysis.run_city_liquidity_winter import decide, falsify, impact


def window(t: str) -> dict:
    f = dict.fromkeys("UQTDZXN", -1)

    def cell(y: int, yes: bool) -> dict:
        return {
            "eligible": True,
            "weak": True,
            "market": True,
            "delayed": yes,
            "current": False,
            "forecast_pct": f,
            "observed_sign": y,
            "observed_pct": y,
        }

    return {
        "origin": t,
        "cities": {
            "北京": cell(1, True),
            "厦门": cell(-1, False),
            "a": cell(-1, False),
            "b": cell(1, False),
        },
    }


def test_matching_requires_every_month() -> None:
    a, b = window("2025-01-12"), window("2025-02-12")
    b["cities"]["b"]["weak"] = False
    out = falsify([a, b], "北京", "厦门")
    assert out["same_month"] == {"a": -2} and out["moved"]["b"]["net"] == 1
    assert out["own"]["drop_best"] == 0 and not out["supported"]
    assert out["other"]["net"] == 0


def test_missing_donor_not_a_negative_vote() -> None:
    a = window("2025-01-12")
    a["cities"]["厦门"]["delayed"] = None
    assert impact([a], "北京", "北京", matched=True)["net"] == 0
    assert impact([a], "厦门", "北京")["net"] == -1
    assert not falsify([a], "厦门", "北京")["same_month"]


def test_delayed_not_current_and_market_only() -> None:
    f = dict.fromkeys("UQTDZXN", -1)
    c = {
        "eligible": True,
        "series": [None, None, None, {"yes": True}],
        "forecast_pct": {**f, "B": 0.5},
    }
    out = decide({**f, "B": -1}, c, True, False)
    assert out["forecast_pct"]["M"] == 0.5 and out["forecast_pct"]["B"] == -1
    assert out["delayed"] and out["current"] is None
