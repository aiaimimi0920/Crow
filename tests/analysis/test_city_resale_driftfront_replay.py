"""Independent sign sequences, midpoint errors and combinatorial upper bounds."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import groupby
from math import prod
from statistics import median

import numpy as np
import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_driftshrink_replay import LAST as PARENT
from tests.analysis.test_city_resale_driftshrink_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-driftfront-20261216-v1.json"
SHA = "adc326c8c6fa8f5efb4bd422bfa1a18c2528e23def29d3d2fc06ece00e424608"


def rebuild(g, z, prior, dates, prices, lag):
    donors = set(g["groups"]["donors"]) - {"兰州"}
    names = ["primary", "other48", "market16"]
    pools = {
        k: i for i, key in enumerate(names) for k in g["groups"][key] if k not in donors
    }
    archive = defaultdict(list)
    labels, rows, cuts = {}, {}, []
    totals = {key: {"all": {}, "late": {}} for key in names}
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
        if i < 19:
            continue
        a = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        center = median(a[k] for k in donors)
        full = t in prior["corrections"]
        assert full == (m - 37 >= ix("2013-05"))
        active = []
        for k, j in pools.items():
            h = sign(a[k])
            past = archive[k][-6:]
            archive[k].append([h, sign(center)])
            if not full or h * sign(center) != -1:
                continue
            ratio = (Fraction.from_float(a[k]) + h * Fraction.from_float(1e-10)) / (
                Fraction.from_float(a[k]) - Fraction.from_float(center)
            )
            gain = -h * sign(labels[t, k])
            cuts.append(
                (
                    ratio,
                    h,
                    j + (0 if lag == 2 else 3),
                    [gain, gain * int(i >= 105), gain * int(t >= "2022")],
                )
            )
            n = sum(x == y == h for x, y in past)
            valid = not any(0 in v for v in past)
            x, y = past[-1]
            kind = (
                "flat"
                if not x * y
                else (
                    "market"
                    if x == y == h
                    else "local"
                    if x == y
                    else "ongoing"
                    if x == h
                    else "swapped"
                )
            )
            actions = ""
            if sign(0.5 * center + 0.5 * a[k]) == -h:
                actions = "D"
                if valid and kind == "market":
                    actions = "PBD" if n > 3 else "BD"
                if valid and kind == "local":
                    actions = "CD"
                active.append((j, gain, str(h) + ":" + kind))
            rows.setdefault(t, {})[k] = {
                "prior": kind,
                "valid": valid,
                "count": n,
                "actions": actions,
            }
        common = int(len({j for j, _, _ in active}) == 3)
        for j, gain, tag in active:
            for part, q in totals[names[j]].items():
                if part == "late" and t < "2022":
                    continue
                q.setdefault(tag, Counter()).update(
                    n=1, net=gain, common=common, common_net=common * gain
                )
    assert rows == z["rows"]
    for key, v in totals.items():
        assert v == z["signal"][key]["flow"]
    verify_stats(z, g, labels, rows)
    if lag == 2:
        expected = {(-1, -1, -1): 186, (1, -1, 1): 21, (-1, -1, 1): 1}
    else:
        expected = {(-1, -1, -1): 186, (1, -1, 1): 19, (-1, -1, 1): 3}
    late = Counter()
    for w in g["windows"][-52:]:
        t = w["origin"]
        assert t >= "2022-01"
        center = median(w["cities"][k]["forecast_pct"]["A"] for k in donors)
        for k in g["groups"]["primary"]:
            h = sign(w["cities"][k]["forecast_pct"]["A"])
            y = sign(labels[t, k])
            if h != y or "D" in rows.get(t, {}).get(k, {}).get("actions", ""):
                assert k == "北京"
            late[h, sign(center), y] += 1
    assert late == expected
    return cuts


def options(cuts):
    state = np.zeros((6, 3), dtype=int)
    yield state.copy()
    for _, group in groupby(sorted(cuts), key=lambda q: q[0]):
        for _, _, j, v in group:
            state[j] += v
        yield state.copy()


def summarize(paths):
    x = np.array(paths)
    positive = np.all(x[:, :, 0] > 0, axis=1) & np.all(x[:, :, 1:] >= 0, axis=(1, 2))
    return {
        "paths": len(paths),
        "positive": sum(positive),
        "best": x[:, :, 0].min(axis=1).max(),
        "maximum": x.max(axis=0).T.tolist(),
    }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_driftfront():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    cuts = []
    for s, lag in (("initial", 2), ("revision", 1)):
        cuts.extend(
            rebuild(base[s], doc["publication_proxy"][s], prior[s], dates, prices, lag)
        )
    up, down = (list(options([r for r in cuts if r[1] == h])) for h in (1, -1))
    assert summarize(list(options(cuts))) == doc["frontier"]["common"]
    assert summarize([a + b for a in up for b in down]) == doc["frontier"]["split"]
