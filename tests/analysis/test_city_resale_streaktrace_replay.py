"""Countercheck all first calls, switch origins, vintage pairs and scores."""

from collections import defaultdict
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
from tests.analysis.test_city_resale_gtvhabit_replay import LAST as PARENT
from tests.analysis.test_city_resale_gtvhabit_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtvstreak_replay import LAST as STREAK
from tests.analysis.test_city_resale_origin_replay import paths

LAST = "city-resale-streaktrace-20261216-v1.json"
SHA = "eb82becf729683f75a09242c04dd669336ed23f58913e868e414372758098591"


def flow(w, records):
    m = ix(w["reference_month"])
    seen = {i: r for i, r in records.items() if r["public_by_day"] < w["issued_on"]}
    if max(seen, default=-1) != m or m - 1 not in seen or m % 12 == 0:
        return None, None
    votes = []
    for field in ("residential", "deposit", "mortgage", "starts"):
        v = [
            seen[j]["residential_supply"][field][1]
            if field == "starts"
            else seen[j][field + "_yoy_tenths"]
            for j in (m - 1, m)
        ]
        if None in v:
            return None, None
        votes.append(sign(v[1] - v[0]) if abs(v[1] - v[0]) >= 2 else 0)
    return votes, max(seen[j]["public_by_day"] for j in (m - 1, m))


def switch(path, windows, m, k, records):
    a = windows["revision", m]
    b = windows["initial", m]
    e, l = [path[s, ix(w["origin"]), k] for s, w in (("revision", a), ("initial", b))]
    vote, day = flow(b, records)
    kind = None
    if e[0] == l[0] and e[1] != l[1]:
        if l[0] == l[1]:
            kind = "revision"
        else:
            assert path["initial", ix(a["origin"]), k][0] == l[1]
            funded = bool(vote and vote[:3] == [l[1]] * 3)
            held = e[1] != e[0] and e[1] == l[1]
            assert funded or held
            kind = "both" if funded and held else "fund" if funded else "hold"
    early = [*e[:6], e[7], e[6]]
    late = [*l[:6], l[7], l[6]]
    start = max((j for j in range(7) if early[j] == late[j]), default=-1) + 1
    return {
        "early": early,
        "late": late,
        "votes": vote,
        "day": day,
        "issued": [a["issued_on"], b["issued_on"]],
        "last": "NUXZBLA"[start] if start < 7 else None,
        "funding": kind,
    }


def actions(g, parent, prices, records):
    candidates = {}
    moves = {}
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        m = ix(w["reference_month"])
        for k, r in parent["rows"].get(t, {}).items():
            if "P" not in r["actions"]:
                continue
            ticks = [prices[j][k] for j in range(m - 2, m + 1)]
            votes, day = flow(w, records)
            f = w["cities"][k]["forecast_pct"]
            old = g["windows"][i - 1]["cities"][k]["forecast_pct"]
            h = sign(f["A"])
            assert -h == sign(old["A"]) != 0
            flags = ""
            if h * (prod(2 * x + h for x in ticks) - 2000**3) < 0:
                flags = "B"
                if h * (ticks[2] - 1000) <= 0 and (not votes or votes[:3] != [h] * 3):
                    flags = "PB"
            if h * f["N"] < 0:
                flags += "C"
            if h * f["N"] > 0 and h * old["N"] < 0:
                flags += "D"
            candidates.setdefault(t, {})[k] = {
                "actions": flags,
                "ticks": ticks,
                "day": day,
                "votes": votes,
            }
            if flags:
                moves.setdefault(t, {})[k] = {"actions": flags}
    return candidates, moves


def check_exclusions(z, g, candidates, labels, first):
    for group, r in z["signal"].items():
        excluded = {a: [] for a in "PBCD"}
        for w in g["windows"]:
            t = w["origin"]
            for k, info in candidates.get(t, {}).items():
                if k not in g["groups"][group]:
                    continue
                net = -sign(w["cities"][k]["forecast_pct"]["A"] * labels[t, k])
                for a, values in excluded.items():
                    if a in info["actions"]:
                        first[group, a, k, w["reference_month"]].append(
                            (w["issued_on"], net)
                        )
                    else:
                        values.append(net)
        assert r["excluded"] == {a: [len(v), sum(v)] for a, v in excluded.items()}


def check_first(doc, first):
    for group, r in doc["earliest"].items():
        for arm, result in r.items():
            nets = [min(v)[1] for key, v in first.items() if key[:2] == (group, arm)]
            assert result == [len(nets), sum(nets)]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_streaktrace():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    base = read(STREAK)["publication_proxy"]
    records = {
        ix(x["observation_month"]): x
        for x in read("city-resale-pipeline-source-20261214-v1.json")["sources"]
    }
    panel, dates, prices = context(doc)
    path = paths(read, panel)
    windows = {
        (s, ix(w["reference_month"])): w for s, g in panel.items() for w in g["windows"]
    }
    expected = {}
    first = defaultdict(list)
    for i, stage in enumerate(("revision", "initial")):
        g = panel[stage]
        z = doc["publication_proxy"][stage]
        labels = outcomes(stage, g, prices, dates)
        candidates, moves = actions(g, base[stage], prices, records)
        assert candidates == z["candidates"] and moves == z["rows"]
        verify_stats(z, g, labels, moves)
        check_exclusions(z, g, candidates, labels, first)
        for w in g["windows"]:
            t, m = w["origin"], w["reference_month"]
            for k in candidates.get(t, {}):
                entry = expected.setdefault(m, {}).setdefault(k, {"net": [None, None]})
                entry["net"][i] = -sign(
                    w["cities"][k]["forecast_pct"]["A"] * labels[t, k]
                )
                for j, tag in enumerate(("now", "before")):
                    entry[tag] = switch(path, windows, ix(m) - j, k, records)
    assert expected == doc["pairs"]
    check_first(doc, first)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
