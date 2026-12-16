from scripts.analysis.city_resale_bandpolicy import action, decide, profile, update
from scripts.analysis.city_resale_identity import histories


def test_strict_opposition_and_rounding_boundary():
    assert profile(-0.3, [1001] * 3, 999) == (1, -1, 1)
    assert profile(-1, [1000, 1001, 1002], 1002) == (2, 0, -1)
    assert profile(3, [1005] * 3, 1000) == (3, 1, 0)
    assert profile(0, [1005] * 3, 999) is None
    assert profile(1, [None, 1000, 1001], 999) is None


def test_gain_and_lower_loss_must_both_hold():
    assert action((36, 1, -1, -1), "B") == 0.5
    assert action((36, 1, -1, -1), "L") == -0.5
    assert action((36, 1, -2, -1), "B") == -0.5
    assert action((36, 1, -2, -1), "C") == 0.5
    assert action((36, 0, -2, 0), "B") == 1
    assert action((36, 1, -1e-11, 0), "B") == 1
    assert action((35, 1, -2, -1), "B") == 1
    assert action((12, 1, -2, -1), "G") == -0.5


def test_no_current_month_or_own_group_and_equal_month_weight():
    def row(y):
        return {
            "forecast_pct": {"A": 2},
            "observed_pct": y,
            "observed_sign": 1 if y > 0 else -1,
            "profile": (2, 1, 0),
        }

    h = {}
    ids = {"甲": "test", "乙": "train", "丙": "train"}
    update(h, {"甲": row(99), "乙": row(-3), "丙": row(2)}, ids, {"train"})
    assert h["B", 2, 1] == [1, 0, 0, 0]
    update(h, {"乙": row(-1)}, ids, {"train"})
    assert h["B", 2, 1] == [2, 1, -3, -1]
    result, stats = decide(2, -1, (2, 1, 0), h)
    update(h, {"乙": row(-1)}, ids, {"train"})
    assert stats == [2, 1, -3, -1] and result["B"] == 2
    schedule = [
        {
            "origin": "2018-01-12",
            "reference_month": "2017-11",
            "target_month": "2018-07",
            "label_ready": "2018-08-15",
            "issued_on": "2018-01-12",
        },
        {
            "origin": "2018-09-12",
            "reference_month": "2018-07",
            "target_month": "2019-03",
            "label_ready": "2019-04-15",
            "issued_on": "2018-09-12",
        },
    ]
    assert list(histories(schedule)) == [0, 0]
