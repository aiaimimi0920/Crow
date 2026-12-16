"""Recheck the crossing from upstream ledgers, with set-based target purging."""

from collections import Counter, defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_origin_replay import paths
from tests.analysis.test_city_resale_streaklease_replay import LAST as PARENT
from tests.analysis.test_city_resale_streaklease_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streaktrace_replay import LAST as TRACE
from tests.analysis.test_city_resale_streaktrace_replay import check_first, flow

LAST = "city-resale-streakcross-20261216-v1.json"
SHA = "969644be96a4a20d4e629f5d03ae7b296dcd27819b0c5b493613a374a5ae8ce0"


def history_at(path, windows, records, stage, t, k):
    values = path[stage, t, k]
    n, u = values[:2]
    result = {"signs": [*values[:6], values[7]]}
    if stage == "initial" and t > ix("2013-05"):
        votes, day = flow(windows[stage, t], records)
        first = path[stage, t - 1, k][0]
        rn, ru = path["revision", t - 1, k][:2]
        money = bool(votes and n * first < 0 and votes[:3] == [first] * 3)
        prior = rn * ru < 0 and n * ru < 0
        assert u == (-n if money or prior else n)
        kind = (
            "both"
            if prior and money
            else "fund"
            if money
            else "hold"
            if prior
            else None
        )
        result.update(
            reason=kind,
            first=first,
            earlier=windows["revision", t - 1]["issued_on"],
            day=day,
            votes=votes,
        )
    return result


def events(g, stage, path, windows, records):
    result = {}
    for w in g["windows"][20:]:
        t = ix(w["origin"])
        for k, c in w["cities"].items():
            before = windows[stage, t - 1]["cities"][k]["forecast_pct"]
            f = c["forecast_pct"]
            if f["A"] * before["A"] >= 0 or f["A"] * f["N"] >= 0:
                continue
            flags = "PB" if before["A"] * before["N"] < 0 else "B"
            current = path[stage, t, k]
            if set(current[2:6]) == {sign(f["A"])}:
                flags += "C" if current[1] == sign(f["A"]) else "D"
            result.setdefault(w["origin"], {})[k] = {
                "actions": flags,
                "month": w["reference_month"],
                "path": [
                    history_at(path, windows, records, stage, j, k) for j in (t - 1, t)
                ],
            }
    return result


def overlap(base, windows):
    prints = set()
    targets = set()
    for stage, z in base.items():
        for t, rows in z["rows"].items():
            for k, r in rows.items():
                if "C" in r["actions"]:
                    prints.add((windows[stage, ix(t)]["reference_month"], k))
                    targets.update(range(ix(t) + 1, ix(t) + 7))
    excluded = {
        w["origin"]
        for w in windows.values()
        if not targets.isdisjoint(range(ix(w["origin"]) + 1, ix(w["origin"]) + 7))
    }
    return prints, excluded


def stats(rows, r):
    assert len(rows) == r["n"]
    assert sum(v[2] for v in rows) == r["net"]
    assert sum(v[3] for v in rows) == r["adverse"]
    assert sum(v[4] for v in rows) == pytest.approx(r["delta"], abs=1e-8)
    years = Counter()
    for t, k, net, _, _ in rows:
        years[t[:4]] += net
    assert r["net"] - max([0, *years.values()]) == r["drop_year"]


def spaced(rows):
    out = []
    for r in sorted(rows):
        if not any(k == r[1] and ix(r[0]) - ix(t) < 6 for t, k, *_ in out):
            out.append(r)
    return out


def evaluate(g, z, labels, prices, prints, excluded, first):
    for group, record in z["signal"].items():
        seq = g["windows"][0 if group == "primary" else 19 :]
        n = sum(w["origin"] not in excluded for w in seq) * len(g["groups"][group])
        assert n == record["n"]
        for a, item in record["results"].items():
            total = []
            beyond = []
            for w in seq:
                t = w["origin"]
                for k, r in z["rows"].get(t, {}).items():
                    if k not in g["groups"][group] or a not in r["actions"]:
                        continue
                    f, y = w["cities"][k]["forecast_pct"]["A"], labels[t, k]
                    net = -sign(f * y)
                    m = w["reference_month"]
                    if (m, k) not in prints:
                        beyond.append(net)
                    first[group, a, k, m].append((w["issued_on"], net))
                    stressed = prod(
                        2 * prices[ix(t) + j][k] + sign(f) for j in range(1, 7)
                    )
                    total.append(
                        (
                            t,
                            k,
                            net,
                            -sign(f) * sign(stressed - 2000**6),
                            abs(y + f / 2) - abs(y - f),
                        )
                    )
            assert item["outside_print"] == [len(beyond), sum(beyond)]
            kept = [r for r in total if r[0] not in excluded]
            q = item["outside"]
            stats(kept, q)
            assert q["spaced"] == sum(r[2] for r in spaced(kept))
            assert q["mae_change"] == pytest.approx(q["delta"] / n)
            if a == "P":
                stats(spaced(total), record["spaced"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_streakcross():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel, dates, prices = context(doc)
    path = paths(read, panel)
    records = {
        ix(r["observation_month"]): r
        for r in read("city-resale-pipeline-source-20261214-v1.json")["sources"]
    }
    windows = {(s, ix(w["origin"])): w for s, g in panel.items() for w in g["windows"]}
    prints, excluded = overlap(read(TRACE)["publication_proxy"], windows)
    assert sorted(excluded) == doc["exclude"]
    assert sorted(map(list, prints)) == doc["prints"]
    first = defaultdict(list)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        moves = events(g, stage, path, windows, records)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        evaluate(g, z, labels, prices, prints, excluded, first)
    check_first(doc, first)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
