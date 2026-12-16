from collections import Counter

import pytest

from scripts.analysis.city_resale_pathquota import permute
from scripts.analysis.run_city_resale_pathquota import block, interval


def test_ties_preserve_original_order():
    raw = {
        k: {"recent": 0.2, "B": b, "P": 0.4}
        for k, b in zip("abc", [0.1, 0.6, 0.2], strict=True)
    }
    result = permute(raw)
    assert result["b"]["actions"] == "PB"
    assert result["c"]["scores"]["P"] == 0.2
    assert permute({}) == {}


def test_crossing_reassigns_one_alarm_without_changing_quota():
    raw = {
        "a": {"recent": 0.3, "B": 0.9, "P": 0.1},
        "b": {"recent": 0.3, "B": 0.1, "P": 0.8},
    }
    data = {k: v["scores"] for k, v in permute(raw).items()}
    stats = Counter()
    assert block(data, {"a": -1, "b": 1}, stats) == 1
    assert stats["PB_flip_swaps"] == 1 and stats["PB_flip_net_delta"] == 2
    assert stats["CD_alert_fp_delta"] == -1
    data["a"]["P"] = 0.2
    with pytest.raises(ValueError, match="budget"):
        block(data, {}, Counter())


def test_fixed_block_year_retains_replication_dependence():
    assert interval([[1]] * 6 + [[0, 0]] * 6) == pytest.approx([1 / 3, 1 / 3])
