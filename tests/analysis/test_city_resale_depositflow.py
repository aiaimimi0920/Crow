"""No observed transitions means persistence, not a directional prior."""

from scripts.analysis.city_resale_depositflow import hindsight, transport


def test_missing_state_and_flat_are_distinct():
    paths = [[-1, -1, -1, -1]]
    assert transport(paths, 0, 1, False)["expectation"] == 0
    assert transport(paths, 1, 2, False)["expectation"] == 6
    assert transport(paths, 0, 1, True)["expectation"] == -6


def test_lag_gap_is_excluded_and_expected_votes_are_exact():
    paths = [[-1, 1, 1, 1]]
    z = transport(paths, -1, 1, False)
    assert z["matrix"] == [[1, 0, 1], [0, 1, 0], [0, 0, 3]]
    assert z["expectation"] == sum(1 - 2 ** (1 - j) for j in range(2, 8))
    assert transport(paths, -1, 2, False)["expectation"] > z["expectation"]


def test_oracle_separates_month_state_and_individual():
    tape = [
        {
            "origin": "2015-03-12",
            "rows": {k: {"parent": True, "start": int(k == "a")} for k in "abcd"},
            "cities": {k: {"observed_sign": 1 if k in "ab" else -1} for k in "abcd"},
        }
    ]
    result = hindsight(tape, "abcd")
    assert result["all"]["ceilings"] == [0, 1, 2]
    assert result["late"]["ceilings"] == [0, 0, 0]
