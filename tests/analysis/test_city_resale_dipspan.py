from scripts.analysis.city_resale_dipspan import correct, streaks, train


def test_equal_months_exclude_future_and_other_durations():
    months = [
        (f"2020-{i:02}-12", "2021-08-02", [("x", 1, 12), ("y", 1, 11)])
        for i in range(1, 13)
    ]
    data = {(t, "x"): (i, 0) for i, (t, _, _) in enumerate(months)}
    data.update({(t, "y"): (700, 0) for t, _, _ in months})
    assert not train(months, "2021-08-12", "2021-08-01", 1, True, {})["n"]
    assert (
        train(months[:-1], "2021-08-12", "2021-08-02", 1, True, data)["value"] is None
    )
    assert train(months, "2021-08-12", "2021-08-02", 1, True, data)["value"] == 5.5


def test_missing_direction_breaks_old_streak():
    def row(t, i, h):
        return t, t + i, {"k": {"R": h}}

    v = streaks(
        {
            "initial": [row("a", "1", 1), row("b", "1", -1), row("c", "1", 1)],
            "revision": [row("a", "2", 1), row("b", "2", 0), row("c", "2", -1)],
        }
    )
    assert v == {"initial": {("b", "k"): (-1, 2)}, "revision": {}}


def test_only_shrink_or_flip():
    assert [correct(-3, -1, k) for k in "PBC"] == [1.5, 1.5, -3]
    assert [correct(-3, 1, k) for k in "PBC"] == [-1, -3, -1]
    assert [correct(1, v, "P") for v in (None, 0, 2)] == [1, 1, 1]
