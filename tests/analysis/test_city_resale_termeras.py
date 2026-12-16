from scripts.analysis.city_resale_termeras import effect, episodes, stable


def row(t, y):
    return {
        "origin": t,
        "cities": {
            "a": {
                "cell": "-+-",
                "forecast_pct": {"L": 2},
                "observed_pct": y,
                "forecast_sign": {"P": -1, "L": 1},
                "observed_sign": y,
            }
        }
        if y
        else {},
        "terms": {"month": "2019-01"},
    }


def test_transitive_overlap_and_exact_six_month_boundary():
    rows = [row(str(j), -1 if j in (0, 5, 10, 16) else 0) for j in range(17)]
    z = episodes(rows)
    assert [g["net"] for g in z["runs"]] == [3, 1]
    assert z["drop_best"] == 1 and z["tail"] == [1, 4]


def test_empty_is_not_evidence():
    assert episodes([]) == {"runs": [], "drop_best": 0, "tail": [1, 1]}
    assert effect({}, ["---"]) == [0, 0]


def test_year_removal_must_still_improve():
    rows = [row("2014-04", -1), row("2019-04", 1)]
    assert stable(["-+-"], {"x": rows}) == {
        "group": "x",
        "removed": "2014",
        "net": -1,
        "delta_sum": 1,
    }
    assert stable(["-+-"], {"x": [row("2014", -1), row("2019", -1)]}) is None
