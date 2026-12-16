import pytest

from scripts.analysis.city_resale_turnbreadth import faster, flags


def test_two_quarters_must_clear_the_printing_interval():
    assert not faster([999] * 3 + [1000] * 3)
    assert faster([998] * 3 + [1000] * 3)
    with pytest.raises(ValueError, match="two full"):
        faster([1000] * 5)


@pytest.mark.parametrize(
    "now,tag,broad",
    [
        ([998, 1001, 1000], "11", True),
        ([1001, 998, 1000], "11", False),
        ([1000, 1000, 1000], "01", False),
        ([1002, 999, 999], "01", False),
        ([1002, 1001, None], "missing", False),
    ],
)
def test_flat_alone_is_not_a_turn(now, tag, broad):
    f, t = flags(
        [[995] * 3] * 3 + [[1000] * 3] * 2 + [now], [995] * 3 + [1001] * 3, 1000
    )
    assert f["P"] and f["R"] and t == tag
    assert f.get("H", False) == broad and f.get("B", False) == (t == "11")


def test_one_fast_band_cannot_certify_a_city():
    f, t = flags([[999, 1003, 1003]] * 3 + [[1001, 1001, 1001]] * 3, [1000] * 6, 999)
    assert t == "10" and f["C"] and not any(f[a] for a in "BYHPR")
