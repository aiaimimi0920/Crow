"""Drop each vote independently. Enumerate all five-month outcome subsets."""

from itertools import combinations
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_dipmargin_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipmargin_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_dipmargin_replay import verify
from tests.analysis.test_city_resale_dipquant_replay import check
from tests.analysis.test_city_resale_gtv_replay import ROOT, context, ix, load, sign
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER
from tests.analysis.test_city_resale_volstrata_replay import verify_distribution

LAST = "city-resale-dipbalance-20261216-v1.json"
SHA = "44d0c4611f250530799f9289c832c4d08a58fae2c245eecba15f5ab363b2e01a"


def rebuild(tape, i, pools, city):
    if i < 2 or any(
        not pool <= tape[j].keys() for j in range(i - 2, i + 1) for pool in pools
    ):
        return "", [], False
    directions = {}
    for k in set.union(*pools):
        values = [tape[j][k] for j in range(i - 2, i + 1)]
        if values in ([1, 1, -1], [-1, -1, 1]):
            directions[k] = values[-1]
    assert directions[city] == -1

    def net(skip):
        return [
            sum(v for k, v in directions.items() if k in members - skip)
            for members in pools
        ]

    def enabled(skip):
        return bool(directions.keys() - skip) and all(t >= 0 for t in net(skip))

    active = enabled({city})
    changes = sorted(
        k for k in directions if k != city and enabled({k, city}) != active
    )
    scores = net({city})
    flags = ""
    if active:
        flags = "P" if changes else "PB"
    if scores[int(city in pools[0])] > 0:
        flags += "C"
    if all(t > 0 for t in scores):
        flags += "D"
    return flags, changes, enabled(set()) != active


def evidence(rows, g, months, keys):
    verify(rows, g)
    c = g["concentration"]
    active = [r for r in rows if "P" in r["actions"]]
    verify_distribution(rows, "origin", c["matched"])
    check([r for r in rows if r["self_effect"]], c["self_effect"])
    assert c["effects"].keys() == keys
    for city, v in c["effects"].items():
        lost = [r for r in active if city in r["changes"]]
        added = [r for r in rows if r not in active and city in r["changes"]]
        check(lost, v["lost"])
        check(added, v["added"])
        assert v["net"] == sum(
            r["net"] for r in rows if ("P" in r["actions"]) != (city in r["changes"])
        )
    assert c["worst"] == min(v["net"] for v in c["effects"].values())
    by_month = [[r["net"] for r in active if r["origin"] == m] for m in months]
    assert c["months"] == sum(bool(x) for x in by_month)
    if active:
        assert c["equal"] == pytest.approx(mean(mean(v) for v in by_month if v))
    else:
        assert c["equal"] is None
    for k, v in c["exclude"].items():
        cuts = ["2020-12", "2022-12"] if k == "both" else [k]
        check(
            [r for r in active if min(abs(ix(r["origin"]) - ix(t)) for t in cuts) >= 6],
            v,
        )
    sums = list(map(sum, by_month))
    start = len(months) // 2
    assert c["halves"] == [sum(sums[:start]), sum(sums[start:])]
    assert c["phases"] == [sum(sums[i::6]) for i in range(6)]
    for width in (12, 24):
        assert c["drop"][str(width)] == min(
            [sum(sums)]
            + [sum(sums[:i] + sums[i + width :]) for i in range(len(sums) - width + 1)]
        )
    for field in ("delete", "both"):
        assert c["stress"][field] == sum(r[field] for r in active)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipbalance():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    panel, _, prices = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    issues = sorted(
        (w["issued_on"], s, w["origin"], list(w["cities"]))
        for s, g in panel.items()
        for w in g["windows"]
    )
    tape = [
        {k: sign(forecasts[s, t, k]["R"]) for k in keys} for _, s, t, keys in issues
    ]
    lookup = {(s, t): i for i, (_, s, t, _) in enumerate(issues)}
    for stage, g in panel.items():
        pools = [set(g["groups"][j]) for j in ("joint", "market16")]
        months = [w["origin"] for w in g["windows"]]
        z = doc["publication_proxy"][stage]
        pooled = []
        for key in ("primary", "other48", "market16"):
            ref = source["publication_proxy"][stage]["deeper"][key]
            expected = []
            for q in ref["ledger"]:
                t, k = q["origin"], q["city"]
                a, changes, effect = rebuild(tape, lookup[stage, t], pools, k)
                ticks = [prices[ix(t) + j][k] for j in range(1, 7)]
                stress = {
                    f: sign(
                        min(
                            prod(2 * v - h for v in sub)
                            for sub in combinations(ticks, 5)
                        )
                        - 2000**5
                    )
                    for f, h in (("delete", 0), ("both", 1))
                }
                r = {j: v for j, v in q.items() if j != "signals"}
                expected.append(
                    dict(r, actions=a, changes=changes, self_effect=effect, **stress)
                )
            assert expected == z[key]["ledger"]
            evidence(
                expected,
                z[key],
                months if key == "primary" else months[19:],
                set.union(*pools),
            )
            pooled.extend(expected)
        evidence(pooled, z["pooled"], months, set.union(*pools))
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
