from scripts.analysis.city_resale_pathmargin import study


def test_missing_cells_are_not_zeros_available_for_reassignment():
    blocks = [
        {"x": (True, "B"), "y": (False, "")},
        {"x": (False, ""), "y": (True, "B"), "z": (False, "B")},
        {"z": (False, "")},
    ]
    assert study(blocks, False)["tables"] == 6
    both = study(blocks, True)
    assert both["tables"] == 2
    assert both["arms"]["B"]["hist"] == {"0": 1, "2": 1}
    assert both["arms"]["B"]["tail"] == 0.5
    assert both["arms"]["P"]["hist"] == {"0": 2}


def test_no_possibility_of_swapping_with_only_one_eligible_city():
    z = study([{"x": (True, "C")}, {"x": (False, "")}], True)
    assert z["tables"] == 1 and z["arms"]["C"]["expected"] == 1
