from datetime import date

from scripts.analysis.city_resale_edgespan import FIELDS, actions, span, vote


def test_endpoint_difference_no_intermediate_rounding_and_no_releases_on_issue_day():
    data = {
        date(2023, m, 1): (date(2023, m + 1, 15), dict.fromkeys(FIELDS, m))
        for m in range(2, 7)
    }
    end = date(2023, 6, 1)
    day = date(2023, 7, 16)
    assert span(data, end, day, 2) == {"changes": [2, 2], "sign": 1}
    assert span(data, end, date(2023, 7, 15), 2) is None
    assert span(data, end, day, 3) is None
    assert vote([-2, -1]) == vote([1, 3]) == vote([-2, 3]) == 0


def test_quarter_comparison_requires_adverse_rounding_in_both_directions():
    for h in (1, -1):
        info = {"sign": -h, "two": {"sign": -h}, "three": None}
        assert actions(info, h, [1000 + h] * 3 + [1000] * 3)["actions"] == "B"
        assert actions(info, h, [1000 + 2 * h] * 3 + [1000] * 3)["actions"] == "PBC"
        assert actions(info, -h, [1000] * 6) is None
        info["two"] = None
        info["three"] = {"sign": -h}
        assert actions(info, h, [1000 + 2 * h] * 3 + [1000] * 3)["actions"] == "D"
