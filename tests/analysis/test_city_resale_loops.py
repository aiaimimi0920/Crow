import pytest

from scripts.analysis.city_resale_loops import bridge, diagnose, intersect


def test_endpoint_contact_and_scale():
    assert intersect([1000], [1001])
    assert not intersect([1000], [1002])
    assert intersect([1000, 1000, 1000], [1001])
    assert not intersect([1000, 1000, 1000], [1003])


def test_skip_middle_level_only_not_its_return():
    steady = [1000] * 3
    shift = [1000, 990, 990]
    assert bridge(steady, shift, steady, steady, steady) == {
        "jan_fixed": False,
        "feb_fixed": False,
        "both_fixed": True,
        "both_annual": True,
    }
    bad = bridge(steady, [1010, 990, 990], steady, steady, steady)
    assert not bad["both_fixed"] and not bad["both_annual"]


def test_fail_if_flag_cannot_be_reproduced():
    data = {t: {"k": [1000, 1000]} for t in ("2015-01", "2015-12", "2016-01")}
    with pytest.raises(ValueError, match="unreproduced"):
        diagnose(data, {"2016-01": ["k"]})
