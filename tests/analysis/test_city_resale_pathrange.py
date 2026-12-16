from scripts.analysis.city_resale_pathrange import classify, zone


def test_support_denominators():
    assert zone(36, 2, 21, 36) == "low"
    assert zone(36, 36, 21, 36) == "in"
    assert zone(36, 34, 2, 34) == "high"
    assert zone(36, 2, 2, 34) == "in"


def test_qualification_precedes_extrapolation():
    assert classify(36, 1, [3] * 35) == "early"
    assert classify(36, 0, [1] * 36) == "alone"
    assert classify(36, 2, [1] * 25 + [2] * 11) == "short"
    assert classify(36, 2, [0] * 24 + [2] * 12) == "high"
