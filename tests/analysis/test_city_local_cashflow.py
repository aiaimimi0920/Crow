from scripts.analysis.run_city_local_cashflow import contrast, signal, vote


def series() -> dict:
    months = ["2024-12"] + [f"2025-{i:02}" for i in range(1, 7)]
    return {
        m: {
            "state": "usable",
            "public_by_day": f"2025-{i + 1:02}-10",
            "observation_month": m,
            "loan": 1000 if not i else i * i,
            "saving": 100 if not i else 15 * i - i * i,
        }
        for i, m in enumerate(months)
    }


def test_year_end_cancels_once() -> None:
    data = series()
    assert contrast(list(data.values()), "loan", True, True) == (18, 3)
    assert contrast(list(data.values()), "loan", True, False) == (27, 2)
    assert contrast(list(data.values()), "loan", False, True) == (1018, 4)
    s = signal(data, "深圳", "2025-07-12", "2025-07-12")
    assert s and s["yes"]
    assert signal(data, "北京", "2025-07-12", "2025-07-12") is None


def test_missing_or_unpublished() -> None:
    data = series()
    assert signal(data, "深圳", "2025-07-12", "2025-07-10") is None
    data["2025-02"]["state"] = "monthly"
    assert signal(data, "深圳", "2025-07-12", "2025-07-12") is None
    data["2025-02"]["state"] = "usable"
    data["2025-06"]["saving"] = 100
    s = signal(data, "深圳", "2025-07-12", "2025-07-12")
    assert s and not s["yes"] and s["credit"]


def test_current_and_delayed_votes_do_not_mix() -> None:
    c = {"eligible": True, "regime": True, "current": {"yes": True}, "delayed": None}
    assert vote(c, "now") and not vote(c, "both")
    assert not vote({**c, "regime": False}, "now")
    assert not vote({**c, "eligible": False}, "now")
