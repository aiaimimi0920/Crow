from scripts.analysis.city_resale_peakpeer import assign, leads, rotations


def test_cyclic_masks_hold_group_size_and_do_not_add_cities():
    keys = ["北京", "武汉", "温州", "宜昌", "长沙"]
    groups = rotations(keys)
    assert groups[0] == {"北京", "武汉"}
    assert len(groups) == len(keys)
    assert all(len(mask) == 2 and mask <= set(keys) for mask in groups)
    assert all(sum(k in mask for mask in groups) == 2 for k in keys)


def test_separate_two_thirds_votes_include_no_self():
    assert leads(({"a", "b"}, {"b", "c"}), {"a", "b", "c"}) == (True, True)
    assert leads(({"a"}, {"b"}), set()) == (False, False)


def test_rounding_can_veto_group_but_not_raw_lead():
    ticks = {
        "北京": [1001] * 6,
        "武汉": [1000] * 6,
        "温州": [995] * 6,
        "宜昌": [995] * 6,
    }
    active, moves = assign("北京", ticks, rotations(ticks))
    assert "D" in active and "R" in active and "S" not in active
    assert "G" in active and not moves[0]
    ticks["武汉"] = [999] * 6
    active, moves = assign("北京", ticks, rotations(ticks))
    assert "H" in active and "O" not in active and moves[0]
