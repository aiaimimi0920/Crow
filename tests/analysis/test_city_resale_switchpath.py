import pytest

from scripts.analysis.city_resale_switchpath import classify, match


@pytest.mark.parametrize("s", [-1, 1])
def test_local_path_is_relative_to_revision(s):
    assert classify(-s, s, s) == "fresh"
    assert classify(s, s, s) == "return"
    assert classify(s, -s, s) == "opposed"
    assert classify(-s, -s, s) == "opposed"
    assert classify(0, s, s) == "zero"
    assert classify(s, 0, s) == "zero"


def group(*rows):
    return {
        "audit": {"events": [[t, "city", s, "state", "layer", v] for t, s, v in rows]},
        "pairs": {
            "D-N": {
                "net": sum(v for _, _, v in rows),
                "gained": sum(v == 1 for _, _, v in rows),
                "lost": sum(v == -1 for _, _, v in rows),
            }
        },
    }


def test_matched_direction_is_not_just_matched_time():
    main = group((1, -1, 1), (2, 1, -1), (3, -1, 0))
    small = group((2, -1, 1), (1, -1, 1), (4, 1, -1))
    out = match(main, small)
    assert all(v["count"] == 1 for v in out.values())
    assert out["opposite"] == {"count": 1, "main": -1, "market": 1}
    with pytest.raises(ValueError, match="truth"):
        match(main, group((1, -1, -1)))
    with pytest.raises(ValueError, match="duplicate"):
        match(main, group((1, -1, 1), (1, -1, 1)))
    small["pairs"]["D-N"]["net"] = 0
    with pytest.raises(ValueError, match="unreconciled"):
        match(main, small)
