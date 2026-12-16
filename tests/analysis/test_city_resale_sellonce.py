"""Clock consumed on notification, even without an A reversal."""

from scripts.analysis.city_resale_sellonce import combine, emit


def test_conflict():
    assert combine(1, -1) == combine(-1, 1) == 0
    assert combine(0, -1) == combine(-1, -1) == -1


def test_half_year():
    memory = {}
    assert emit(memory, 1, "2022-10-12", 0) == 0
    assert emit(memory, 1, "2022-11-12", 1) == 1
    assert emit(memory, 2, "2023-02-12", -1) == -1
    assert emit(memory, 1, "2023-04-12", -1) == 0
    assert emit(memory, 1, "2023-05-12", -1) == -1
