from datetime import date

from scripts.analysis.city_resale_qcooling import action, slope, study


def test_overlap_cancels_shared_reports_and_keeps_signed_coefficients():
    cal = {}
    for year in (2019, 2020):
        for m in range(1, 7):
            cal[date(year, m, 1)] = (
                date(year, m + 1, 10),
                {"ytd": {"flow_yi": m * m * (2 if year == 2020 else 1), "tick_yi": 1}},
            )
    info = {"month": "2020-06", "sign": 1}
    assert slope(cal, "2020-07-10", info, 3) is None
    diff = slope(cal, "2020-07-11", info, 3)["delta"]
    # Each year contributes June YTD minus twice March YTD: six half-ticks.
    assert diff == {"delta": 18, "radius": 3, "sign": 1}
    assert slope(cal, "2020-07-11", info, 1)["delta"] == {
        "delta": 6,
        "radius": 4,
        "sign": 1,
    }


def test_break_in_previous_quarter_remains_excluded():
    assert slope({}, "2024-05-12", {"month": "2024-03", "sign": 1}, 3) is None


def test_start_date_change_does_not_change_the_original_control():
    c = {
        "forecast_pct": {"J": 1, "N": 1},
        "forecast_sign": {"J": 1, "N": 1, "U": 1},
        "eligible": False,
        "net": 2,
        "high": False,
    }
    info = {
        "votes": {"S": -1, "W": -1, "C": 1},
        "two": None,
        "last": None,
        "repeat": None,
    }
    q = {"delta": {"sign": -1}, "prior": {"sign": 1}}
    calls = action(c, (1, 1), info, q, None)
    assert calls["D"] == calls["R"] == calls["P"] == 1
    assert calls["B"] == calls["H"] == calls["E"] == -0.5
    assert action(c, None, info, q, q)["E"] == 1
    assert action({**c, "eligible": True}, (1, 1), info, None, None)["D"] == -0.5


def test_spaced_counts_ignore_consecutive_months_for_same_city():
    rows = [
        {
            "origin": f"2019-0{i}-12",
            "cities": {"A": {"forecast_sign": {"B": 1, "J": -1}, "observed_sign": 1}},
            "quarter": None,
            "month": None,
        }
        for i in range(1, 8)
    ]
    s = study(rows, "B", "J")
    assert (s["net"], s["spaced"], s["outside"], s["equal_month"]) == (7, 2, 7, 1)
