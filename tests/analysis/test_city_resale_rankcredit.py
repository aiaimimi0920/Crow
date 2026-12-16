import pytest

from scripts.analysis.city_resale_rankcredit import flags, leave_two, ranks, reports


def test_provincial_exclusion_and_ties():
    calls = {str(i): i + 1 for i in range(8)}
    provinces = {k: k for k in calls}
    assert ranks(calls, provinces)["1"] == 0
    assert ranks(dict.fromkeys(calls, 1), provinces) == dict.fromkeys(calls, 2)
    assert not ranks(calls, dict.fromkeys(calls, "same"))
    assert not ranks({**calls, "7": 0}, provinces)


@pytest.mark.parametrize("h", [-1, 1])
def test_stall_and_loan_direction(h):
    assert flags(h, 1000, -h, h) == "PAC"
    assert flags(h, 1000 + h, -h, -h) == "A"
    assert flags(h, 1000 - h, -h, -h) == "PABCD"
    assert flags(h, 1000 - h, 0, -h) == "BC"
    assert flags(h, 1000, 0, 0) == "C"


def test_report_deletion_counts_a_shared_row_once():
    events = [(2, ["a", "b"]), (1, ["b"]), (-2, ["d"]), (1, ["c"])]
    assert leave_two(events) == {"net": -2, "excluded": ["b", "c"]}
    assert leave_two([]) == {"net": 0, "excluded": []}
    with pytest.raises(ValueError, match="cancelled"):
        reports(
            {
                "s": 1,
                "bands": {"C": [[0, 1], [0, 1]]},
                "panels": {"C": {"radius_yi": 0}},
            }
        )
