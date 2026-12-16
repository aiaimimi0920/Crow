from scripts.analysis.city_resale_bandmix import (
    SIMPLEX,
    clip,
    envelope,
    feasible,
    flags,
)


def test_clipping_edges_and_singletons():
    edge = clip(SIMPLEX, (0, 0, -1))
    assert edge == ((1, 0, 0), (0, 1, 0))
    assert clip(edge, (-1, 0, 0)) == ((0, 1, 0),)
    assert clip(edge, (-1, -1, 1)) == ()


def test_rational_intersection():
    line = clip(clip(SIMPLEX, (0, 0, -1)), (2, -3, 0))
    assert set(line) == {(1, 0, 0), (3, 2, 0)}
    assert clip(line, (-2, 3, 0)) == ((3, 2, 0),)


def test_inconsistent_months():
    a = (1000, [1000, 1004, 1004])
    b = (1000, [1004, 1000, 1004])
    assert feasible([a, b]) == ()
    assert envelope([a, b] * 7 + [a]) == {"shape": "empty"}


def test_diagnostic_cannot_refit():
    past = [(1000, [1000, 1006, 1006])] * 12
    latest = [(1000, [998, 1001, 1001])] * 3
    q = envelope(past + latest)
    assert q["range"] == ["-6", "-9/2"] and q["fits"] is False
    assert flags(1, q) == "PAVW"
    # Two positive bands support D and W, but not the old fixed mixtures.
    assert flags(-1, q) == "DW"
    assert envelope(past + latest[:2] + [(1000, [None, 1001, 1001])]) == {
        "shape": "missing"
    }


def test_half_grid_boundary_and_control():
    q = {"range": ["-3", "-3/2"], "total": -1, "bands": [-3, 0, -2], "free": [-4, 2]}
    assert flags(1, q) == "BDVW"
    assert flags(1, {**q, "total": -2}) == "C"
    assert flags(0, q) == ""


def test_fixed_and_changing_mix():
    q = envelope(
        [(1000, [1000] * 3)] * 12
        + [
            (1000, [998, 1001, 1001]),
            (1000, [1001, 998, 1001]),
            (1000, [1001, 1001, 998]),
        ]
    )
    assert q["range"] == ["0", "0"] and q["free"] == [-6, 3]
    assert flags(1, q) == "W"
