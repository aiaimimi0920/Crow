from scripts.analysis.city_resale_pathflow import FIELDS, design, sales, vector


def report(m, day, n):
    return {"observation_month": m, "public_by_day": day, **dict.fromkeys(FIELDS, n)}


def test_same_day_is_excluded_and_missing_pair_does_not_fall_back():
    rows = [
        report("2024-02", "2024-03-15", 10),
        report("2024-03", "2024-04-15", 11),
        report("2024-04", "2024-05-15", 30),
    ]
    w = {"origin": "2024-05-12", "issued_on": "2024-05-15"}
    assert sales(rows, w)["votes"] == [0, 0, 0]
    w["issued_on"] = "2024-05-16"
    assert sales(rows, w)["votes"] == [1, 1, 1]
    rows[-1][FIELDS[0]] = None
    assert sales(rows, w)["value"] is None
    assert sales(rows[::2], w)["state"] == "no_pair"


def test_zero_and_absent_are_different_when_delaying_one_source():
    current = {"sales": {"value": 0}, "credit": {"value": -1}}
    old = {"sales": {"value": None}, "credit": {"value": 1}}
    v = design(current, old)
    assert v["P"] == [1, 1, 0, -1] and v["lag_both"] == [0, 1, 0, 1]
    assert v["lag_sales"] == [0, 1, 0, -1] and v["lag_credit"] == [1, 1, 0, 1]
    assert list(vector([1, 0, 1], 1, v["P"])) == [1, 0, 1, 1, 1, 0, 0.5]
