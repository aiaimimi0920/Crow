from scripts.analysis.city_resale_streakrelay import controls, crossed, flags


def test_swap_must_reverse_both():
    assert crossed([1, -3], [-1, 0.5])
    assert not crossed([1, -3], [-1, 0])
    assert not crossed([1, -3], [2, -1])
    assert not crossed([-1, -3], [-1, 1])
    assert flags(True, True, True) == "PBCD"
    assert flags(False, False, True) == "CD"
    assert flags(True, False, False) == "PBD"
    assert flags(False, True, False) == "PD"


def test_same_side_conditional_support():
    rows = [
        {"origin": "t", "h": h, "net": v, "actions": a}
        for h, v, a in ((1, 1, "PB"), (1, -1, "B"), (-1, 1, "B"))
    ]
    assert controls(rows) == {"alternatives": 1, "distribution": [[-1, 1], [1, 1]]}
