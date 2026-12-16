import pytest

from scripts.analysis.city_resale_brakelead import ceiling, features, pulses


def test_new_relative_record_can_fire_while_price_is_still_falling():
    paths = {"a": [1000] * 24 + [990, 988, 999], "b": [1000] * 24 + [997] * 3}
    assert features(paths)["a"] == {"level": 4, "b": 20, "actions": "PABCD"}
    assert len(pulses(paths["a"])) == 25
    with pytest.raises(ValueError, match="incomplete"):
        features({"a": [999] * 26})


def test_center_adjustment_can_remove_raw_record_but_not_the_rank():
    a = [1000] * 24 + [990, 990, 999]
    b = [1000, 1000, 969] + [1000] * 21 + [996, 996, 997]
    assert features({"a": a, "b": b})["a"]["actions"] == "BCD"


def test_entry_is_strict_except_for_quarter_return_and_ties_do_not_win():
    x = [1000] * 24 + [998, 998, 1001]
    weak = [1000] * 24 + [998] * 3
    result = features({"a": x, "b": x, "c": weak, "d": weak})
    assert result["a"]["actions"] == "AD"
    # A relative record set at the start of the quarter still counts.
    prior = [1000] * 24 + [990] * 3
    assert features({"a": x, "b": x, "c": prior, "d": prior})["a"]["actions"] == "D"
    assert features({"a": x, "b": x})["a"]["level"] == 2
    for tail, level in [
        ([999, 999, 1003], 0),
        ([999, 1000, 998], 1),
        ([998, 998, 1000], 4),
    ]:
        z = features({"a": [1000] * 24 + tail, "b": weak})["a"]
        assert z["level"] == level


def test_ceiling_may_abstain_but_cannot_split_ties():
    assert ceiling([]) == ceiling([(1, -1)]) == 0
    assert ceiling([(2, 1), (2, -1), (1, 1), (1, 1), (0, -1)]) == 2
