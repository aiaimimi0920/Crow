"""Independently check equal budgets, cancelled ratios and exact price order."""

from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_demand35_replay import (
    GROUPS,
    LAYER,
    MIRROR,
    ROOT,
    SPAN,
    cap_values,
    combine,
    context,
    inputs,
    ix,
    load,
    outcomes,
    plans,
    timeline,
    verify,
)
from tests.analysis.test_city_resale_demand35_replay import LAST as PARENT
from tests.analysis.test_city_resale_demand35_replay import SHA as PARENT_SHA

LAST = "city-resale-demandnet-20261216-v1.json"
SHA = "f665d46cc6f625c91f2aab5e3b192411b07bcc2a3830605dc258592f256ec794"


def selector(prices, counts):
    def choose(t, keys, f, values):
        chosen = dict.fromkeys(keys, "")
        if len(keys) < 2 or any(f[k][1] is None for k in keys):
            return chosen
        y = {k: prod(prices[m][k] for m in range(ix(t) + 1, ix(t) + 7)) for k in keys}
        counts[t] = {}
        for arm in "PBCD":
            scores = {}
            for k in keys:
                e, s = f[k]
                scores[k] = {"P": e * s, "B": s, "C": e, "D": values[t, k]["cap"]}[arm]
            best = max(scores.values())
            chosen[min(k for k in keys if scores[k] == best)] += arm
            pairs = [(i, j) for i in keys for j in keys if y[i] > y[j]]
            split = [(i, j) for i, j in pairs if y[i] > 10**18 > y[j]]

            def points(part, score=scores):
                return [
                    sum(
                        2 if score[i] > score[j] else int(score[i] == score[j])
                        for i, j in part
                    ),
                    2 * len(part),
                ]

            counts[t][arm] = points(pairs) + points(split)
        return chosen

    return choose


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_demandnet():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    mirror, span = map(read, (MIRROR, SPAN))
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    book = inputs()
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        events = timeline(g)
        assert events == results[s]["timeline"]
        for group in GROUPS:
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            q = results[s][group]
            counts = {}
            verify(
                q,
                s,
                events,
                seq,
                issued,
                keys,
                values,
                truth,
                prices,
                dates,
                book,
                selector=selector(prices, counts),
            )
            assert q["concordance"] == counts
            pairs[group].extend(q["ledger"])
    for group, rows in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
