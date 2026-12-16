"""Independent feasible-median enumeration and next-snapshot change counts."""

from collections import Counter
from itertools import pairwise, product
from math import prod

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_firstdip_replay import derive
from tests.analysis.test_city_resale_opening_replay import (
    CODES,
    book,
    compare,
    days,
    indicators,
)
from tests.analysis.test_city_resale_opening_replay import LAST as PARENT
from tests.analysis.test_city_resale_opening_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-openingedge-20261216-v1.json"
SHA = "9616f44f509b1ce6bd44aa2bedf58c28224d5d04f4379f25a9708feb36afccc6"


def split(t, snapshot, lag):
    dates = days(snapshot["origin"])
    mid = ix(t) - lag
    cut = [ix(d[:4] + "-" + d[4:6]) for d in dates]
    out = {}
    for k, data in snapshot["data"].items():
        x = [data[3 * i : 3 * i + 3] for i, v in enumerate(cut) if v == mid]
        y = [data[3 * i : 3 * i + 3] for i, v in enumerate(cut) if v == ix(t)][:7]
        assert len(y) == 7
        out[k] = x, y
    return out


def checks(old, week):
    if "-" in "".join(old):
        return None
    peak = tuple(max(int(d[i]) for d in old) for i in range(3))

    def qualifies(state):
        return (
            (peak[0] > 1 or peak[1] > 0 or peak[2] > 1)
            and state != peak
            and all(x <= y for x, y in zip(state, peak, strict=True))
        )

    possible = []
    for i, limit in enumerate((3, 2, 3)):
        known = [int(v[i]) for v in week if v[i] != "-"]
        possible.append(
            [
                j
                for j in range(limit + 1)
                if sum(x > j for x in known) < 4 and sum(x < j for x in known) < 4
            ]
        )
    cases = [qualifies(state) for state in product(*possible)]
    last = next((i for i in range(7, 0, -1) if "-" not in week[i - 1]), 0)
    return {
        "last": last,
        "edge": last > 3 and qualifies(tuple(map(int, week[last - 1]))),
        "certain": all(cases),
        "possible": any(cases),
    }


def later(series):
    counts = Counter()
    for t, u in pairwise(sorted(series)):
        x = split(t, series[t], 1)
        y = split(t, series[u], 1)
        for k in CODES:
            a, b = x[k], y[k]
            full = ["-" not in "".join(old + week) for old, week in (a, b)]
            active = [
                ok and checks(*v)["certain"] for ok, v in zip(full, (a, b), strict=True)
            ]
            counts.update(
                n=1,
                filled=int(full == [False, True]),
                lost=int(full == [True, False]),
                both=int(all(full)),
                revised=int(all(full) and a != b),
                added=int(active == [False, True]),
                removed=int(active == [True, False]),
                added_full=int(all(full) and active == [False, True]),
            )
    return counts


def derive_policy(series, lag):
    delta = Counter()
    policy = {}
    for t, r in series.items():
        prior = indicators(t, r, lag)
        states = policy[t + "-12"] = {}
        for k, data in split(t, r, lag).items():
            v = states[k] = checks(*data)
            e = bool(v and v["edge"])
            old = bool(prior[k] and prior[k]["pressure"] and prior[k]["ease"])
            if old and not e:
                delta["removed"] += 1
            if e and not old:
                delta["added_complete" if prior[k] else "added_incomplete"] += 1
    return policy, delta


def actions(orig, series, mapping):
    rows = {}
    for t, batch in orig.items():
        if t not in series:
            continue
        for k, r in batch.items():
            state = series[t][mapping[k]]
            flags = ""
            if state:
                if state["edge"]:
                    flags = "PB" if "P" in r["actions"] else "B"
                if "P" in r["actions"]:
                    if state["certain"]:
                        flags += "C"
                    if state["possible"]:
                        flags += "D"
            rows.setdefault(t, {})[k] = {
                "actions": flags,
                "complete": state is not None,
                "certain": bool(state and state["certain"]),
                "possible": bool(state and state["possible"]),
            }
    return rows


def review(q, keys, rows, mapping, labels, prices, calls, lag):
    support = dict(
        q["support"],
        complete=q["complete_month"],
        pressure=q["certain"],
        ease=q["possible"],
    )
    converted = {
        t: {k: dict(r, h=r["certain"], e=r["possible"]) for k, r in batch.items()}
        for t, batch in rows.items()
    }
    compare(dict(q, support=support), keys, converted, mapping, labels, prices, calls)
    counts = Counter(n=0, saved=0, lost=0, net=0, adverse=0)
    delta = 0
    for t, batch in rows.items():
        if ix(t) - lag in (ix("2022-05"), ix("2022-11")):
            continue
        for k in keys.intersection(batch):
            if "P" in batch[k]["actions"]:
                y = labels[t, k]
                a = calls[t, k]
                worst = (
                    prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                counts.update(
                    n=1,
                    saved=int(y > 0),
                    lost=int(y < 0),
                    net=sign(y),
                    adverse=sign(worst),
                )
                delta += abs(y + a / 2) - abs(y - a)
    counts["delta"] = delta
    assert q["excluded"] == pytest.approx(dict(counts), abs=1e-10)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_openingedge():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    areas = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    mapping = {city: k for k, v in CODES.items() for city in areas[v]}
    source = book(doc)
    assert later(source) == doc["changes"]
    snapshots = []
    for s, lag in (("initial", 2), ("revision", 1)):
        z = doc["publication_proxy"][s]
        g = base[s]
        calls = {
            (w["origin"], k): c["forecast_pct"]["A"]
            for w in g["windows"]
            for k, c in w["cities"].items()
        }
        labels, orig, peers = derive(g, dates, prices, lag)
        policy, delta = derive_policy(source, lag)
        assert policy == z["policy"] and delta == z["changes"]
        rows = actions(orig, policy, mapping)
        control = actions(peers, policy, mapping)
        assert rows == z["rows"] and control == z["control"]
        verify_stats(z, g, labels, rows)
        donors = set(g["groups"]["donors"]) - {"兰州"}
        for name, q in z["edge"].items():
            ref = name == "peers"
            keys = donors if ref else set(g["groups"][name]) - donors
            review(
                q, keys, control if ref else rows, mapping, labels, prices, calls, lag
            )
        snapshots.append(
            {
                (w["reference_month"], k): sign(labels[w["origin"], k])
                for w in g["windows"]
                for side in (rows, control)
                for k, v in side.get(w["origin"], {}).items()
                if "P" in v["actions"]
            }
        )
    x, y = snapshots
    assert doc["paired"] == {
        "initial_only": len(x.keys() - y.keys()),
        "revision_only": len(y.keys() - x.keys()),
        "common": [[m, k, x[m, k], y[m, k]] for m, k in sorted(x.keys() & y.keys())],
    }
