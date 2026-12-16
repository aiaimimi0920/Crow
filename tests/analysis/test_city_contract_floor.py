import pytest

from scripts.analysis.run_city_contract_floor import decide, high


def test_strict_release_and_lower_bound():
    q: dict = {"after": [14999, 15001, 60], "normalized": True}
    assert not high("深圳", q, "2023-07-12")
    q["after"][0] = 15000
    assert high("深圳", q, "2023-07-12")
    assert not high("北京", q, "2023-07-12")
    with pytest.raises(ValueError, match="unpublished"):
        high("深圳", q, "2023-04-11")


def test_local_and_joint_filter_separate_evidence():
    f = dict.fromkeys("UQTDZB", -2)
    a: dict = {"after": [45000, 45000, 60], "normalized": True}
    b = {"after": [15000, 15000, 62], "normalized": False}
    group = {"北京": a, "深圳": b}

    def call(k):
        p = decide(f, k, "2025-01-12", group, None)["forecast_pct"]
        return [p[j] for j in "BMN"]

    assert call("深圳") == [-2, 1, -2]
    assert call("北京") == [1, 1, -2]
    b["normalized"] = True
    assert call("北京") == [1] * 3
    a["after"][0] = 44999
    assert call("北京") == [-2] * 3
    assert call("深圳") == [1, 1, -2]
    assert call("宜昌") == [-2] * 3
