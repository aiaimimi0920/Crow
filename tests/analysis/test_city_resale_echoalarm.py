import pytest

from scripts.analysis.city_resale_echoalarm import Analogues, decide, select


def test_spacing_uses_calendar_not_density():
    m = [1, 2, 7, 9, 13, 22, 37]
    assert select([0, 1, 2, 3, 4, 5, 6], m, 6) == [0, 2, 4, 5, 6]
    assert select([1, 0, 2, 3, 4, 5, 6], m, 6) == []
    assert select([1, 0, 2, 3, 4, 5, 6], m, 1) == [1, 0, 2, 3, 4]


def test_equal_distance_picks_recent_month_and_first_city():
    fit = Analogues(52, 16)
    row = [0.0] * 9
    for i in range(36):
        assert fit.score(row) is None
        fit.add(
            f"{2020 + i // 12}-{i % 12 + 1:02}-12",
            ["a", "b"],
            [(row, (1, 0.5)), (row, (-1, -0.5))],
        )
    rate, v = fit.score(row)
    assert rate == 0.5
    assert v["B"][:2] == [5, 0.5]
    assert [t for t, k in v["B"][2]] == [
        "2022-12-12",
        "2022-06-12",
        "2021-12-12",
        "2021-06-12",
        "2020-12-12",
    ]
    assert v["C"][2][-1] == ("2022-08-12", "a")
    with pytest.raises(ValueError, match="noncausal"):
        fit.add("2022-12-12", ["a"], [(row, (1, 0.5))])


def test_neighbor_averages_per_month_not_per_city():
    fit = Analogues(52, 52)
    for i in range(36):
        keys = ["a"] if i % 2 else ["a", "b", "c"]
        fit.add(
            f"{2020 + i // 12}-{i % 12 + 1:02}-12",
            keys,
            [([0] * 9, (1 if i % 2 else -1, 0))] * len(keys),
        )
    assert fit.score([0] * 9)[0] == 0.5


def test_only_amplitude_arm_shrinks_without_reversing():
    f = {"A": -2, "H": -2, "B": 1}
    assert decide(f, None)["B"] == -2 and decide(f, None)["E"] == 1
    v = decide(f, [0.2, {"B": [3, 0.1], "P": None, "C": [4, 0], "R": [2, 1]}])
    assert v["B"] == v["Y"] == 1 and v["T"] == -1
    assert v["P"] == v["R"] == v["L"] == v["C"] == -2
    v = decide(f, [0.2, {"B": [4, 0]}])
    assert v["Y"] == 1 and v["T"] == v["B"] == v["L"] == -2
