import pytest

from scripts.analysis.city_resale_bandbridge import choose, restore
from scripts.analysis.run_city_resale_bandbridge import merge


def test_veto_only_overlapping_stale_reversal():
    x = choose(3, -2, True, True, False)
    assert x["X"] == x["V"] == -2 and x["O"] == x["W"] == 1
    assert choose(3, -2, True, False, False)["X"] == 1
    y = choose(3, -2, True, True, True)
    assert y["X"] == y["I"] == 3 and y["B"] == 1
    assert choose(3, -2, False, True, True)["X"] == 3
    with pytest.raises(ValueError):
        choose(1, 2, True, False, False)
    with pytest.raises(ValueError):
        choose(1, -2, False, False, True)


def test_record_must_be_strict():
    assert restore(5, 5, "long") and not restore(5, 5, "short")
    assert restore(6, 5, "short") and not restore(6, 5, "long")
    assert restore(1, None, "both") and not restore(1, None, "none")


def test_reject_incompatible_sources():
    with pytest.raises(ValueError, match="incompatible"):
        merge({"sources": {"a": "x"}}, {"sources": {"a": "y"}})
