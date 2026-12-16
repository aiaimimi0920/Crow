import pytest

from scripts.analysis import city_resale_macroanalog as analog
from scripts.analysis.city_resale_macroanalog import choose, eligible, matches, midrank


def test_strictly_before_visible_month_and_issue():
    current = {"reference_month": "2018-05", "issued_on": "2018-07-12"}
    old = {"target_month": "2018-04", "label_ready": "2018-05-20"}
    assert eligible(old, current)
    assert not eligible({**old, "target_month": "2018-05"}, current)
    assert not eligible({**old, "label_ready": "2018-07-12"}, current)


def test_ties_and_separation():
    assert midrank([2, 4, 2, 1]) == [5, 8, 5, 2]
    choices = [
        (1, "2018-04-12"),
        (1, "2018-03-12"),
        (2, "2017-04-12"),
        (2, "2017-03-12"),
        (3, "2019-03-12"),
    ]
    assert choose(choices) == ["2018-03-12", "2017-03-12", "2019-03-12"]
    assert choose(choices[:-1]) == []


def test_same_history_for_ablations_and_minimum():
    hist = {f"{2014 + i // 12}-{1 + i % 12:02d}-12": [1] * 9 for i in range(35)}
    assert not any(matches(hist, [1] * 9).values())
    hist["2016-12-12"] = [1] * 9
    assert not any(matches(hist, None).values())
    assert all(
        v == ["2014-01-12", "2015-01-12", "2016-01-12"]
        for v in matches(hist, [1] * 9).values()
    )
    with pytest.raises(ValueError):
        matches(hist, [1] * 8)


def test_unmatured_labels_never_queried(monkeypatch):
    dates = [f"{2014 + i // 12}-{1 + i % 12:02d}-12" for i in range(37)]
    clock = {
        k: {
            "reference_month": "2018-03",
            "issued_on": "2018-05-12",
            "target_month": "2018-01",
            "label_ready": "2018-02-20",
            "origin": k,
        }
        for k in dates
    }
    clock[dates[-1]]["label_ready"] = "2018-05-12"
    monkeypatch.setattr(analog, "features", lambda *args: [0] * 9)
    queried = []

    def label(peers, w):
        queried.append(w["origin"])
        return -1, -1

    monkeypatch.setattr(analog, "truth", label)
    calls = analog.forecast({}, clock, dates, [])
    assert queried == dates[:36:12] and calls[dates[-1]]["votes"]["B"] == -1
    clock[dates[0]]["target_month"] = "2018-03"
    queried.clear()
    calls = analog.forecast({}, clock, dates, [])
    assert not queried and calls[dates[-1]]["votes"]["B"] == 0
