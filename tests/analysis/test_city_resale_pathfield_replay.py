"""Independently verify all-peer conditioning and matched coverage."""

from collections import defaultdict
from math import exp, fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathrange_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathrange_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathsplit_replay import LAST as SPLIT
from tests.analysis.test_city_resale_pathsplit_replay import scores, training
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathfield-20261216-v1.json"
SHA = "7cf288331be8b9be40954ba3ce5ca9154fba06a5b7ead0c94800cfb530239b8d"


def vectors(i, seq, prices, pool, ids):
    w = seq[i]
    m = ix(w["reference_month"])
    design = {}
    for k in [*pool, *ids]:
        a = w["cities"][k]["forecast_pct"]["A"]
        b = seq[i - 1]["cities"][k]["forecast_pct"]["A"]
        x, y, z = [prices[q][k] - 1000 for q in range(m - 2, m + 1)]
        row = np.array([a, a - b, z, (x + y + z) / 3, (2 * z - x - y) / 2])
        flags = [
            int(sign(a) > 0),
            int(z > 0),
            int(sign(a) > 0) - int(sign(b) > 0),
            int(z > 0) - int(y > 0),
        ]
        design[k] = np.r_[row / (abs(row) + 2), flags]
    rows = {}
    for k, v in design.items():
        if not v[5]:
            continue
        peers = [j for j in pool if j != k]
        mean = np.mean([design[j] for j in peers], axis=0)
        rows[k] = (np.r_[1, v[:5], v[:5] - mean[:5], mean[5:]], peers)
    return rows


def verify_model(blocks, model):
    assert sum(bool(b) for b in blocks) == model["months"]
    x, events = zip(*(r for b in blocks for r in b), strict=True)
    data = np.stack(x)
    for a, (yes, n) in zip("qbcB", np.stack(events).transpose(1, 2, 0), strict=True):
        beta = np.array(model["beta"][a])
        p = 1 / (1 + np.exp(-data @ beta))
        penalty = beta.copy()
        penalty[0] = 1 / (1 + exp(-beta[0])) - 0.5
        assert np.max(abs((yes - n * p) @ data - penalty)) < 2e-10
        ref = model["means"][a]
        if a == "c":
            assert ref == 0.5
        elif n.sum():
            assert abs(yes.sum() / n.sum() - ref) < 1e-12
        else:
            assert ref is None


def verify_support(ref, batch):
    assert ref["n"] == len(batch)
    assert ref["errors"] == sum(y < 0 for y, _ in batch)
    for a in ("B", "P", "old"):
        sample = [(y, v[a]) for y, v in batch if a in v]
        z = ref[a]
        assert z["n"] == len(sample)
        assert z["net"] == -sum(y for y, u in sample if u > 0.5)
        assert z["changed"] == sum(u > 0.5 for y, u in sample)
        if sample:
            assert (
                abs(
                    z["brier"]
                    - fsum((u - int(y < 0)) ** 2 for y, u in sample) / len(sample)
                )
                < 1e-10
            )
        else:
            assert z["brier"] is None


def check(g, z, prior, limits, stage, dates, prices):
    seq = g["windows"]
    labels = {
        (w["origin"], k): (
            prod(prices[ix(w["origin"]) + j][k] for j in range(1, 7)) - 10**18
        )
        / 10**16
        for w in seq
        for k in w["cities"]
    }
    moves = defaultdict(dict)
    stats = defaultdict(list)
    for name, ids, pool in cohorts(g["groups"]):
        assert not set(pool).intersection(
            ids + g["groups"]["primary"] + g["groups"]["external"]
        )
        blocks = {}
        for i, (w, r) in enumerate(zip(seq, z["forecasts"], strict=True)):
            t = w["origin"]
            assert r["origin"] == t
            m = ix(t) - (2 if stage == "initial" else 1)
            assert ix(w["reference_month"]) == m
            assert w["issued_on"] == (t if stage == "initial" else dates[m])
            assert max(dates[j] for j in range(m - 2, m + 1)) <= w["issued_on"]
            ends = [
                j
                for j in range(20, i)
                if ix(seq[j]["origin"]) + 6 < m
                and max(dates[ix(seq[j]["origin"]) + h] for h in range(1, 7))
                < w["issued_on"]
            ]
            assert r["last"] == (max(ends) if ends else None)
            if i < 19:
                continue
            rows = vectors(i, seq, prices, pool, ids) if i >= 20 else {}
            blocks[i] = list(training(t, rows, pool, labels))
            batch = [blocks[j] for j in ends[-36:]]
            ready = (
                len(batch) == 36
                and sum(bool(x) for x in batch) >= 12
                and bool(set(rows).intersection(ids))
            )
            assert ready == (name in r["fits"])
            if ready:
                model = r["fits"][name]
                verify_model(batch, model)
            for k in ids:
                if sign(w["cities"][k]["forecast_pct"]["A"]) <= 0:
                    continue
                values = {}
                if ready:
                    row = r["rows"][k]
                    assert row["fold"] == name
                    pred = scores(model, rows[k][0])
                    for a, p in pred.items():
                        assert abs(p - row["scores"][a]) < 6e-13
                    assert row["actions"] == "".join(
                        a for a in "PBCD" if round(pred[a], 12) > 0.5
                    )
                    moves[t][k] = row
                    values.update(row["scores"])
                if k in prior[i]["rows"]:
                    assert ready
                    values["old"] = prior[i]["rows"][k]["scores"]["P"]
                state = limits[i][name]["state"]
                tag = "common" if "old" in values else "new" if ready else "neither"
                for group, keys in g["groups"].items():
                    if k in keys:
                        for part in (state, tag):
                            stats[group, part].append((sign(labels[t, k]), values))
    for r in z["forecasts"]:
        assert moves[r["origin"]] == r["rows"]
    verify_stats(z, g, labels, moves)
    for group, parts in z["support"].items():
        for tag, ref in parts.items():
            verify_support(ref, stats[group, tag])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_field_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])["publication_proxy"]

    panel = read("city-resale-dissentrank-20261216-v1.json")
    prior = read(SPLIT)
    limits = read(PARENT)
    dates, prices = tables(lambda name: load(name, doc["inputs"][name]))
    for stage, g in panel.items():
        check(
            g,
            doc["publication_proxy"][stage],
            prior[stage]["forecasts"],
            limits[stage]["limits"],
            stage,
            dates,
            prices,
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
