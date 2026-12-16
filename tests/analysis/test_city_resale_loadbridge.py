from collections import Counter

import pytest

from scripts.analysis.city_resale_loadbridge import adverse, merge, replicated, unique


def test_components_never_overlap_or_count_a_credit_only_as_volume():
    assert merge(True, "", 1) == "PACD"
    assert merge(False, "PABD", -1) == "PBCD"
    assert merge(False, "PAC", -1) == "C"
    with pytest.raises(ValueError, match="conflicting"):
        merge(True, "PAB", 1)


def test_half_steps_always_favour_the_original_prediction():
    assert adverse([1000] * 6, 1) == adverse([1000] * 6, -1) == -1
    assert adverse([999] * 6, 1) == adverse([1001] * 6, -1) == 1


def test_same_price_month_uses_earlier_origin_even_if_later_better():
    a = ["2025-03", "2025-01", "x", "A", 1, 1]
    b = ["2025-02", "2025-01", "x", "A", -1, -1]
    z = unique([[a], [b]])
    assert z["P"] == -1 and z["A_n"] == 1


def test_component_replication_cannot_be_borrowed_from_union():
    z = Counter(P_positive=4, A_positive=3, A_drop=2, A_outside=5, B_positive=1)
    assert not replicated(z)
    z.update(B_positive=2, B_drop=1, B_outside=1)
    assert replicated(z)
