import pytest

from scripts.analysis.city_xiamen_crossing import quarters, sources
from scripts.analysis.run_city_xiamen_crossing import combine


def test_annual_interval_and_independent_floor() -> None:
    t = "2024-02-12"
    records = sources()
    r = quarters(records, t, t)
    assert r and r["old"] == [4019, 4019] and r["new"] == [4765, 4766]
    assert r["conservative_lower"] == 4305
    assert r["work"]["growth"] and r["calendar"]["growth"]
    assert quarters(records, t, t, direct=True) is None
    late = [
        {**x, "public_by_day": t} if x["period"] == "2023-Y" else x for x in records
    ]
    assert quarters(late, t, t) is None
    with pytest.raises(ValueError, match="residual"):
        quarters(
            [
                {**x, "units": "20000"} if x["period"] == "2023-Y" else x
                for x in records
            ],
            t,
            t,
        )


def test_no_imputed_august_or_unknown_window() -> None:
    t = "2025-03-12"
    data = sources()
    r = quarters(data, t, "2025-03-17")
    assert r and r["old"] == [3325, 5714] and r["new"] == [7024, 7024]
    for mode in ("work", "calendar"):
        a, b = r[mode]["days"]
        edge = r[mode]["no_growth_boundary"]
        assert edge > 2389
        assert (3325 + edge - 1) * b < 7024 * a <= (3325 + edge) * b
    assert quarters(data, t, t, direct=True) is None
    assert quarters([x for x in data if x["kind"] != "year_high"], t, t) is None
    with pytest.raises(ValueError, match="new financing"):
        quarters(data, "2025-04-12", "2025-04-12")


def test_common_trigger_is_not_a_blanket_reversal() -> None:
    c = {
        "issued_on": "2024-02-12",
        "forecast_pct": {"U": 1, "N": -2, "B": -2},
        "observed_pct": -1,
        "observed_sign": -1,
    }
    data = {"北京": c, "厦门": c, "深圳": c}
    evidence = {"work": {"growth": True}}
    solo = combine(data, evidence, None)["厦门"]["forecast_pct"]
    assert solo["S"] == solo["K"] == solo["D"] == -2 and solo["B"] == 1
    data["深圳"] = {**c, "forecast_pct": {**c["forecast_pct"], "B": 1}}
    paired = combine(data, evidence, None)
    assert paired["厦门"]["forecast_pct"]["S"] == 1
    assert paired["北京"]["forecast_pct"]["S"] == -2
    with pytest.raises(ValueError, match="unsynchronized"):
        combine({**data, "北京": {**c, "issued_on": "2024-02-13"}}, evidence, None)
