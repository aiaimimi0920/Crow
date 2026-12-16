"""Stress the training prefix before measuring the candidate."""

from datetime import date

from scripts.analysis.city_resale_latchseed import decide, mature, rebuild, trials


def test_removing_seed_reopens_suppressed_batches():
    q = {"n": 1, "mean": [1, 1, 1]}
    rows = [
        ("revision", date(2014, 12, 1), "2014-11", q),
        ("initial", date(2015, 1, 1), "2014-11", q),
        ("revision", date(2015, 6, 1), "2015-05", q),
    ]
    assert list(rebuild(rows, set())) == ["2014-11", "2015-05"]
    assert rebuild(rows, {"2014"}) == {
        "2014-11": {"stage": "initial", "origin": "2015-01", **q}
    }
    assert not trials(rows[:1])["accept"]["stable"]
    assert trials(rows)["accept"]["stable"]


def test_no_stale_success_and_no_duplicate():
    q = {"n": 1, "mean": [1, 1, 1]}
    rows = [
        ("revision", date(2014, 6, 1), "2014-05", q),
        ("initial", date(2014, 7, 1), "2014-05", q),
        ("initial", date(2021, 10, 1), "2021-08", {**q, "mean": [1, 1, -0.1]}),
    ]
    p = {"same": trials(rows[2:]), "both": trials(rows)}
    assert len(p["both"]["lessons"]["all"]) == 2
    assert decide(False, p) == "B"
    assert decide(True, p) == "PBCD"


def test_cutoff_before_accessing_labels():
    d = date(2021, 9, 1)
    rows = [
        ("2021-02-12", "initial", date(2021, 2, 1), "2020-12", {"x": {"T": 1}}),
        ("2021-09-12", "initial", d, "2021-07", {}),
    ]
    cal = {date(2021, j, 1): (date(2021, j + 1, 1), {}) for j in range(3, 9)}
    assert not mature(rows, cal, d, d)
    assert not mature(rows, cal, date(2021, 8, 1), date(2021, 9, 2))
