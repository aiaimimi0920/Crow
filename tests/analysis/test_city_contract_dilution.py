from scripts.analysis.run_city_contract_dilution import classify, compare, shifts


def test_dilution_is_not_complement_of_growth() -> None:
    v = [[100, 110, 63], [220, 230, 63]]
    loan = {"state": "usable", "before": [10, 12], "after": [18, 19]}
    assert classify(v, loan)["strict"]
    assert classify(v, {**loan, "after": [18, 20]})["category"] == "overlap"
    assert classify(v, {**loan, "after": [0, 2]})["category"] == "near_zero"
    assert not classify(v, {**loan, "before": [-3, -1]})["strict"]
    assert not classify(v, {"state": "gap"})["signed"]
    assert not classify(None, loan)["strict"]


def test_signed_decline_uses_adverse_denominators() -> None:
    v = [[100, 110, 63], [220, 230, 63]]
    loan = {"state": "usable", "before": [-10, -8], "after": [-25, -23]}
    assert not classify(v, loan)["signed"]
    assert classify(v, {**loan, "after": [-26, -24]})["signed"]
    assert not classify(v, {**loan, "after": [-26, -24]})["strict"]


def test_placebos_preserve_each_city_count_not_just_total() -> None:
    a = shifts([1, 0, -1], [True, False, False])
    b = shifts([0, 1], [True, False])
    assert a == [(1, 1), (0, 0), (1, -1)]
    assert compare(a, b, True) == {"actual": 1, "n": 2, "at_least": 1, "maximum": 1}
    assert compare(a, b, False)["n"] == 6
    assert shifts([], []) == [(0, 0)]
