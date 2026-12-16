"""Rebuild the entire T transition population, not just prior R reversals."""

from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_synthshock_replay import (
    BASE,
    MIRROR,
    SPAN,
    TWIN,
    cap_values,
    check_scores,
    combine,
    compare,
    faster,
    references,
    transitions,
)
from tests.analysis.test_city_resale_synthshock_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthshock_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-synthflow-20261216-v1.json"
SHA = "eab1b4f3d2ed579bb35f9bef0468d65cd1dfa07541ba9f9a39eb1551107c3cc6"


def verify_flow(q, rows):
    assert q["n"] == len(rows)
    assert q["hits"]["T"] == sum(r["y"] < 0 for r in rows)
    for a in ("L", "R", "cap", "value"):
        assert q["hits"][a] == sum(sign(r[a]) == sign(r["y"]) for r in rows)
    months = {r["origin"] for r in rows}
    assert q["monthly"] == {
        t: sum(sign(r["y"]) for r in rows if r["origin"] == t) for t in months
    }
    assert q["net"] == sum(q["monthly"].values())
    assert q["drop_six"] == min(
        sum(v for t, v in q["monthly"].items() if not start <= ix(t) < start + 6)
        for start in range(ix("2012-01"), ix("2026-06"))
    )


def check_route(r, i, fs, s, prices, origins, v, truth, peers, twins):
    k = r["city"]
    t, u = origins[i], origins[i - 1]
    assert r["origin"] == t and r["stage"] == s
    assert r["R"] == v["R"] and r["cap"] == v["cap"]
    a = sign(fs[s, u, k]["R"])
    assert r["prior"] == a
    signs = [
        {name: sign(twins[j]["cities"][k]["forecast_pct"][name]) for name in "LTN"}
        for j in [i - 1, i]
    ]
    assert r["pair"] == signs and r["L"] == signs[-1]["L"]
    assert [p["T"] for p in signs] == [1, -1]
    names = range(3) if k not in peers else [peers.index(k) % 3]
    votes = []
    for n in names:
        pool = [j for x, j in enumerate(peers) if x % 3 != n]
        assert len(pool) == 32 and k not in pool
        if faster(transitions(s, origins[i - 3 : i + 1], pool, fs)):
            votes.append(str(n))
    win = len(votes) > len(names) / 2
    assert r["win"] == win and r["votes"] == votes
    cap = v["cap"]
    path = (
        "held"
        if cap > 0
        else "flat"
        if not cap
        else ("fresh" if a > 0 else "already" if a < 0 else "from_zero")
    )
    assert r["path"] == path
    mask = ""
    if win and cap < 0:
        mask = (
            "P" + ("B" if a > 0 else "C" if a < 0 else "") + ("D" if r["L"] > 0 else "")
        )
    assert r["actions"] == mask
    assert r["value"] == (min(abs(v["R"]) / 2, abs(cap)) if mask else cap)
    for a in mask:
        v[a] = r["value"]
    assert r["y"] == pytest.approx(truth[t, k], abs=1e-10) and r["net"] == sign(
        truth[t, k]
    )
    assert r["adverse"] == sign(
        prod(2 * prices[u][k] - 1 for u in range(ix(t) + 1, ix(t) + 7)) - 2000**6
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthflow():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    prev, mirror, span, base, paired = map(read, (PARENT, MIRROR, SPAN, BASE, TWIN))
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        peers = sorted(g["groups"]["other48"])
        origins = [w["origin"] for w in g["windows"]]
        twins = paired[s]["windows"]
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            references(values, base[s][group], {"fold": "D"})
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            expected = set()
            for i, t in enumerate(origins[22:], 22):
                w = g["windows"][i]
                for k in keys:
                    old, now = [
                        sign(twins[j]["cities"][k]["forecast_pct"]["T"])
                        for j in (i - 1, i)
                    ]
                    if (old, now) != (1, -1):
                        continue
                    expected.add((t, k))
                    r = rows[t, k]
                    assert (
                        t == twins[i]["origin"]
                        and r["issued"] == twins[i]["issued_on"] == w["issued_on"]
                    )
                    m = ix(t) - (2 if s == "initial" else 1)
                    assert (
                        ix(w["reference_month"]) == ix(r["month"]) == m
                        and dates[m] <= r["issued"] < dates[m + 1]
                    )
                    check_route(
                        r, i, fs, s, prices, origins, values[t, k], truth, peers, twins
                    )
            assert expected == rows.keys() and len(rows) == len(q["ledger"])
            assert {j for j, r in rows.items() if "B" in r["actions"]} == {
                (r["origin"], r["city"])
                for r in prev[s][group]["ledger"]
                if "P" in r["actions"]
            }
            pairs[group].extend(rows.values())
            verify_flow(q["all_T"], q["ledger"])
            for win, label in ((True, "yes"), (False, "no")):
                verify_flow(q[label], [r for r in rows.values() if r["win"] == win])
            for tag, stats in q["parts"].items():
                verify_flow(
                    stats, [r for r in rows.values() if r["win"] and r["path"] == tag]
                )
            check_scores(q, seq, keys, values, truth, rows)
        # The at-risk forecast for this diagnostic is T, not the already corrected cap.
        full, simple = (
            [{**r, "cap": r["pair"][-1]["T"]} for r in results[s][name]["ledger"]]
            for name in ("other48", "market16")
        )
        compare(results[s]["comparison"], full, simple, True)
    for group, rows in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
            assert z[group]["candidates"] == combine(
                [{**r, "actions": "P"} for r in rows if r["win"]]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
