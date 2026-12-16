import pytest

from scripts.analysis.city_resale_bearvintage import durations, vote


def test_keep_cities_even_after_they_reverse_and_remove_self():
    pools = [set("abcd"), set("efg")]
    ages = dict.fromkeys("abcdefg", 6)
    record = vote("a", 6, pools, ages, set("abcef"), set("efg"))
    assert record["matched"] == [[3, 2, 0], [3, 2, 3]]
    assert record["actions"] == "PCD"
    ages["b"] = 5
    assert vote("a", 6, pools, ages, set("abcef"), set("efg"))["actions"] == "D"


def test_reset_absence_and_neutral():
    tape = [
        (f"2022-0{i}-12", None, {"k": {"R": v}} if v is not None else {})
        for i, v in enumerate([-1, -1, None, -1, 0, -1], 1)
    ]
    assert [r.get("k", 0) for r in durations(tape).values()] == [1, 2, 0, 1, 0, 1]
    with pytest.raises(ValueError):
        durations(tape[::2])
