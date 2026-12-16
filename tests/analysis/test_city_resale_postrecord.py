from collections import defaultdict

import pytest

from scripts.analysis.city_resale_postrecord import pressure, update


def test_same_month_cannot_look_back_at_itself():
    s = defaultdict(list)

    def step(m, x):
        return update(s, m, {"x": {"a": pressure([x, x + 1, 100, 100], -1)}}, -1)["a"][
            "actions"
        ]

    assert step("2024-01", 90) == ""
    assert step("2024-02", 89) == ""
    assert step("2024-03", 80) == "PBD"
    assert step("2024-03", 70) == ""
    assert step("2024-04", 74) == ""
    assert step("2025-01", 60) == "PBCD"
    with pytest.raises(ValueError):
        step("2024-12", 50)


def test_current_peers_and_global_record():
    s = defaultdict(list)
    start = pressure([11, 12, 10, 10], 1)
    update(s, "2024-05", {"x": {"a": start}, "y": {"b": start}}, 1)
    result = update(
        s,
        "2024-07",
        {
            "x": {
                "a": pressure([16, 17, 10, 10], 1),
                "c": pressure([14, 15, 10, 10], 1),
            },
            "y": {"b": pressure([18, 19, 10, 10], 1)},
        },
        1,
    )
    assert [result[k]["actions"] for k in "acb"] == ["PB", "B", "PBD"]


def test_less_than_par_is_not_record_growth():
    s = defaultdict(list)
    for m, n in (("2024-01", 60), ("2025-01", 80)):
        assert not update(s, m, {"z": {"k": pressure([n, n + 1, 100, 100], 1)}}, 1)[
            "k"
        ]["actions"]
