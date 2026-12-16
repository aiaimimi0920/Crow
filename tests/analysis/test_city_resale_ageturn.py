from scripts.analysis.city_resale_ageturn import deduplicate, prepare


def test_first_table_and_six_month_clock_are_separate():
    rows = [
        {"city": "a", "origin": t, "day": t, "ref": ref, "R": v, "H": 0}
        for t, ref, v in (
            ("2020-07-12", "2020-05", 2),
            ("2020-01-12", "2019-12", 1),
            ("2020-02-12", "2019-12", 4),
            ("2020-03-12", "2020-02", 8),
        )
    ]
    q = deduplicate(rows)
    assert q["unique"]["R"] == 11
    assert q["spaced"]["R"] == 3


def test_all_turns_control_does_not_require_donor_history():
    seq = [(t, t, {"a": {"R": r}}) for t, r in zip("abc", [2, -2, -1], strict=True)]
    book = {
        t: {"cities": {"a": [None, r, r, r, r]}}
        for t, r in zip("abc", [2, -2, -1], strict=True)
    }
    out = prepare(seq, ["a"], book, {t: t for t in "abc"})
    assert [v["A"] for *_, v in out] == [2, -1, -1]
    assert out[1][-1]["H"] == -2
