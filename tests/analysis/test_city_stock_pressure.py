from scripts.analysis.run_city_stock_pressure import decide, project


def test_separate_inventory_drawdown_from_sales():
    f = dict.fromkeys("UQTDZB", -2)
    a = {"stock": 90, "daily_tenths": 10, "months_tenths": 30}
    b = {"stock": 100, "daily_tenths": 10, "months_tenths": 33}

    def signs(pace):
        r = decide(f, a, b, pace)
        return [r["forecast_sign"][k] for k in "BMNX"]

    assert signs(1) == [-1, 1, -1, -1]
    a.update(daily_tenths=11, months_tenths=27)
    assert signs(0) == [-1, -1, 1, -1]
    assert signs(1) == [1, 1, 1, -1]
    f["B"] = 1
    assert signs(1) == [1] * 4


def test_never_splice_vendors():
    def report(v):
        return {
            "vendor": v,
            "public": "2025-01-08",
            "taken": "2026-12-13",
            "cities": {"a": {"stock": 100}},
        }

    reports = {"2025-01": report("wind"), "2025-04": report("ifind")}
    w = {
        "origin": "2025-04-12",
        "issued_on": "2025-04-12",
        "reference_month": "2025-02",
        "target_month": "2025-10",
        "cities": {"a": {"forecast_pct": dict.fromkeys("UQTDZB", -2)}},
    }
    assert project({}, w, reports)["cities"]["a"]["old"] is None
