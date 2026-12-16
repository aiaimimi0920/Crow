from scripts.analysis.run_city_local_liquidity import accelerating, clock, decide


def data() -> dict:
    return {
        f"2025-{i:02}": {
            "public_by_day": f"2025-{i + 1:02}-09",
            "loan": 300 + i * i,
            "saving": 500,
            "demand": 100 + i * i,
        }
        for i in range(1, 8)
    }


def test_strict_day_and_gap() -> None:
    series = data()

    def run(day: str) -> dict:
        return clock(series, "北京", "2025-08-12", day)

    assert run("2025-08-09")["end"] == "2025-06"
    assert run("2025-08-12")["ratio"]
    series["2025-05"]["public_by_day"] = "2025-08-12"
    assert run("2025-08-12")["state"] == "gap"
    assert run("2025-08-13")["state"] == "usable"
    assert clock(series, "北京", "2025-10-12", "2025-10-12")["state"] == "stale"
    series.pop("2025-07")
    assert run("2025-08-12")["state"] == "scope"


def test_boundaries_and_relative_growth() -> None:
    pts = [{"loan": v, "saving": 500} for v in (100, 110, 122)]
    assert not accelerating(pts, "loan", False)
    pts[-1]["loan"] += 1
    assert accelerating(pts, "loan", False)
    assert accelerating(pts, "loan", True)
    pts[-1]["saving"] *= 2
    assert not accelerating(pts, "loan", True)
    assert clock(data(), "厦门", "2025-08-12", "2025-08-12")["demand"] is None


def test_consensus_and_abstention() -> None:
    f = dict.fromkeys("UQTDZBXN", -1)
    prior = {"forecast_pct": f, "pattern": "--------"}
    s = {"state": "usable", "ratio": True, "loan": False, "demand": None}
    assert decide(f, prior, s)["forecast_pct"]["B"] == 0.5
    assert decide(f, prior, s)["forecast_pct"]["M"] == -1
    assert decide(f, prior, None)["forecast_pct"]["B"] == -1
    assert decide(f, {**prior, "pattern": "------+-"}, s)["forecast_pct"]["B"] == -1
