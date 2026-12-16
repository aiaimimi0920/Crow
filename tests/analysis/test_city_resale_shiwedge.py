"""Same-day alignment, tenor selection and rounding at strict inequalities."""

from scripts.analysis.city_resale_shiwedge import combine, flags


def test_same_day_spread():
    a = {"2015-03-02": [1, 30001, 28000], "2015-03-03": [1, 25010, 23540]}
    b = {"2015-03-03": [270, 500, 200], "2015-03-04": [270, 400, 200]}
    assert combine(a, b) == {"2015-03-03": [25010, 23540, 27000, 20000, -1990, 3540]}


def test_resolution():
    assert flags([2, 4, 201, 200, 202, 300], 1) == ""
    assert flags([3, 5, 201, 201, 203, 300], 1) == "PBCD"
    assert flags([-3, -5, -201, -201, -203, -300], -1) == "PBCD"
    assert flags([-3, -5, -201, -201, -203, -300], 1) == ""
    assert flags([300, 400, 200, 0, 100, 400], 1) == "C"
