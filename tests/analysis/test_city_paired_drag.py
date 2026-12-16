from scripts.analysis.run_city_paired_drag import predict, votes


def test_paired_falls_require_identical_sizes_and_latest_confirmation():
    old = [[990, 990, 1000], [990, 990, 1000], [1001, 999, 1000]]
    new = [[999, 999, 1000]] * 3
    x = votes(old, new, [1000] * 3, [999] * 3)
    assert x["B"] and x["012"] and not x["M"] and not x["W"]
    old[-1][0] = 1000
    assert votes(old, new, [999] * 3, [999] * 3)["W"]
    y = votes(old, [[1000, 999, 999]] * 3, [999] * 3, [999] * 3)
    assert y["A"] and y["old"] and y["new"] and y["M"] and y["210"] and not y["B"]


def test_missing_first_month_or_weak_majority_never_changes_call():
    history = [
        {"old": {"a": [999] * 3}, "new": {"a": [998] * 3}, "overall": {"a": 999}}
        for _ in range(3)
    ]

    def value(others=26, local=1):
        return predict("a", 2, local, others, [990, 990, 1001], history)[
            "forecast_pct"
        ]["B"]

    assert value() == -1
    assert value(25) == value(local=-1) == 2
    history[0]["new"] = {}
    assert value() == 2
