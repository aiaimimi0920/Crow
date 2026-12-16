from scripts.analysis.city_resale_breadthsingle import (
    decide,
    depth,
    feasibility,
    stable,
)


def test_simple_and_joint_stresses_differ():
    assert decide(True, [], ["p"]) == "PABD"
    assert decide(True, [], []) == "PABCD"
    assert decide(False, [], []) == "AD"
    assert decide(True, ["p"], []) == "BD"
    regions = {i: i for i in range(4)}
    rows = {
        i: [1002] * 3 + [1000 + x, 1000, 1000] for i, x in enumerate([50, 4, 4, -5])
    }
    assert stable(rows, regions, 1) == (True, [0])


def test_combined_failure_does_not_list_already_excluded_home_province():
    rows = {i: [1000] * 6 for i in range(4)}
    assert stable(rows, {i: i for i in range(5)}, 1) == (False, [0, 1, 2, 3])


def test_depth_checks_shared_shocks_and_spaced_decisions():
    def event(i, k, gain=1):
        return {
            "i": i,
            "year": 2000 + i // 12,
            "key": (i, k),
            "gain": gain,
            "delta": -1,
            "x": 1,
            "y": 1,
        }

    seq = [event(12 * j, j) for j in range(4)]
    assert depth(seq, 70) == 5
    assert depth(seq[:-1], 70) == 4
    assert depth(seq[:2], 70) == 3
    assert depth([event(0, 1), event(1, 1), event(7, 1, -1)], 70) == 2
    assert depth([{**seq[0], "delta": 1}], 70) == 1
    assert depth([event(0, 1), event(100, 2, -1)], 110) == 0
    panels = {("initial", "joint"): (70, seq), ("initial", "primary"): (70, seq[:2])}
    r = feasibility(panels, {"pairs": 1, "common_positive": 1})
    assert r["all"]["pairs"] == [1, 1, 1, 1, 0, 0]
    assert r["without_primary"]["distinct"] == [1] * 6
