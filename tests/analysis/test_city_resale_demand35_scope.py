"""Post-hoc error ceiling: never feed this outcome-dependent set into a rule."""

from math import prod

import pytest

from tests.analysis.test_city_resale_demand35_replay import (
    GROUPS,
    LAST,
    LAYER,
    MIRROR,
    ROOT,
    SHA,
    SPAN,
    cap_values,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)


def distinct_periods(rows):
    """Maximum number of six-month windows with no shared target month."""
    ends = sorted({ix(t) + 6 for t, _ in rows})
    taken = {}
    for end in ends:
        taken[end] = max(
            max(taken.values(), default=0),
            1 + max((v for m, v in taken.items() if m <= end - 6), default=0),
        )
    return max(taken.values(), default=0)


def ceiling(misses, seq):
    bad = [j for j in misses if j[0] in seq]
    stable = [j for j in bad if misses[j][1]]
    groups = {k for _, k in stable}
    return (
        len(bad),
        len(stable),
        sum(distinct_periods([j for j in stable if j[1] == k]) for k in groups),
        distinct_periods(stable),
        sum(misses[j][0] > 0 for j in stable),
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_two_edition_ceiling():
    doc = load(LAST, SHA)

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    mirror, span = map(read, (MIRROR, SPAN))
    reference = {
        "primary": [(62, 52, 17, 10, 31), (4, 3, 3, 2, 0), (0, 0, 0, 0, 0)],
        "other48": [
            (723, 569, 181, 14, 184),
            (262, 208, 77, 8, 115),
            (98, 78, 26, 5, 67),
        ],
        "market16": [(227, 195, 62, 13, 82), (92, 65, 30, 8, 28), (30, 19, 11, 5, 17)],
    }
    for group in GROUPS:
        seq = [w["origin"] for w in panel["initial"]["windows"]]
        if group != "primary":
            seq = seq[19:]
        keys = panel["initial"]["groups"][group]
        values = {}
        for s, g in panel.items():
            assert keys == g["groups"][group]
            values[s] = cap_values(keys, seq, s, group, fs, mirror, span)
        truth = outcomes("initial", panel["initial"], prices, dates)
        missed = {}
        disagree = {}
        for j, v in values["initial"].items():
            t, k = j
            a, b = sign(v["cap"]), sign(values["revision"][j]["cap"])
            y = sign(truth[j])
            if a != b:
                disagree[j] = (a, b, y)
            if a == b and a and a != y:
                ticks = [prices[m][k] for m in range(ix(t) + 1, ix(t) + 7)]
                assert y == sign(prod(ticks) - 1000**6)
                stable = y != 0 and y == sign(prod(2 * x - y for x in ticks) - 2000**6)
                missed[j] = (y, stable)
        assert [
            ceiling(missed, ts) for ts in (seq[:-70], seq[-70:], seq[-52:])
        ] == reference[group]
        if group == "primary":
            assert {j for j, (_, ok) in missed.items() if ok and j[0] in seq[-70:]} == {
                ("2020-08-12", "宜昌"),
                ("2021-06-12", "武汉"),
                ("2021-06-12", "温州"),
            }
            assert {j: v for j, v in disagree.items() if j[0] in seq[-52:]} == {
                ("2022-06-12", "北京"): (1, -1, 1),
                ("2022-07-12", "北京"): (-1, 1, 1),
                ("2026-04-12", "北京"): (1, -1, 1),
            }
            assert all(
                values[s][t, k]["cap"] for s in values for k in keys for t in seq[-52:]
            )
