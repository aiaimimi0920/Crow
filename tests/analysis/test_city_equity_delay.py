import pytest

from scripts.analysis.run_city_equity_delay import Opportunity, lagged, score, supports


def test_shift_only_calendar_gaps() -> None:
    assert lagged([1, 0, 3], 2) == [3, 1, 0]
    with pytest.raises(ValueError, match="gaps"):
        lagged([1, -1], 1)
    with pytest.raises(ValueError, match="gaps"):
        lagged([1, 0], 2)


def test_no_quote_wraparound_or_conflicting_closes() -> None:
    for i in (-1, 0):
        with pytest.raises(ValueError, match="missing or ambiguous"):
            supports([(None, 1)], i, 1)
    with pytest.raises(ValueError, match="future"):
        score([], [], [-1])


def test_fixed_denominators_and_side_counts() -> None:
    a = Opportunity(0, "2015-07-12", "武汉", "primary", 1, 1, False, 1, -1.5, 2)
    b = Opportunity(1, "2023-03-12", "徐州", "fresh", 1, 1, False, -1, 1, -1)
    votes = [(1, 1), (-1, 1)]
    keys, rows = score([a, b], votes, [1, 1])
    assert len(keys) == 2
    assert rows["joint"]["net"] == 0 and rows["joint"]["up"] == 1
    assert rows["recent"]["down"] == rows["without_july"]["net"] == -1
    assert rows["primary"]["mae_delta_pp"] == -1.5 / 700
    assert score([a, b], votes, [0, 0])[0] == set()
