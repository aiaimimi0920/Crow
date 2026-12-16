"""Independent prequential stacking via masked matches and weighted least squares."""

from collections import defaultdict
from math import prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_fernrank_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernrank_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    all_turns,
    check_risk,
    check_scores,
    context,
    ix,
    load,
    outcomes,
    plans,
    probability,
    sign,
    target,
    vectors,
)

LAST = "city-resale-fernpeer-20261216-v1.json"
SHA = "264648f5fa388b6b24b14c8d0edefd9025f66eb69c3931347fdecb47c7291af4"


def blend(history):
    if len(history) < 12:
        return None
    data = [(x, u, y, 1 / len(b)) for b in history.values() for x, u, y in b]
    result = []
    for i in range(2):
        X = np.array([(u - x[i]) * w**0.5 for x, u, y, w in data])
        Y = np.array([(y[i] - x[i]) * w**0.5 for x, u, y, w in data])
        w = np.linalg.lstsq(X[:, None], Y, rcond=None)[0][0]
        result.append(float(np.clip(w, 0, 1)))
    return result


def rebuild(s, g, fs, prices, dates, truth, keys, donors, q, acts):
    feats = vectors(g, s, fs, prices, dates, donors, keys)
    rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
    logged = {(t, k): (p, u) for t, k, p, u in q["donor_predictions"]}
    assert len(rows) == len(q["ledger"]) and len(logged) == len(q["donor_predictions"])
    past = defaultdict(list)
    pool = defaultdict(list)
    for w in g["windows"][20:]:
        t = w["origin"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert all(dates[j] <= w["issued_on"] for j in range(m - 2, m + 1))
        assert dates[m + 1] > w["issued_on"]
        product = {
            k: prod(prices[j][k] for j in range(m - 2, m + 1)) for k in keys + donors
        }
        valid = [u for u in pool if ix(u) + 6 < m]
        assert all(
            dates[j] < w["issued_on"]
            for u in valid
            for j in range(ix(u) + 1, ix(u) + 7)
        )
        records = [(x, 1 / len(pool[u]), y) for u in valid for x, y in pool[u]]
        history = {u: past[u] for u in valid if u in past}
        weights = blend(history)
        memo = {}
        for k in donors + keys:
            if (t, k) not in feats:
                continue
            f = fs[s, t, k]["R"]
            bits = feats[t, k]
            d = sign(f)
            y = target(f, truth[t, k])
            peers = np.array([product[j] for j in donors if j != k])
            u = float((1 + d * np.sign(peers - product[k]).mean()) / 2)
            if len(valid) >= 12 and tuple(bits) not in memo:
                memo[tuple(bits)] = probability(records, bits)
            base = memo.get(tuple(bits))
            if k in donors:
                pool[t].append((bits, y))
                if base is not None:
                    p, val = logged.pop((t, k))
                    np.testing.assert_allclose(p, base[:, 2], atol=6e-13, rtol=0)
                    assert val == pytest.approx(u, abs=1e-15)
                    past[t].append((p, u, y))
                continue
            r = rows.pop((t, k))
            assert r["bits"] == bits and r["rank"] == pytest.approx(u, abs=1e-15)
            assert r["stack_months"] == len(history) and r["stack_last"] == max(
                history, default=None
            )
            assert r["truth"] == y and r["net"] == -d * sign(truth[t, k])
            if base is None:
                assert r["base"] is None
            else:
                np.testing.assert_allclose(r["base"], base, atol=6e-13, rtol=0)
            if weights is None:
                assert r["weights"] is r["p"] is None and not r["actions"]
                continue
            np.testing.assert_allclose(r["weights"], weights, atol=1e-12, rtol=0)
            vals = [
                [(a := v[2]), u, (1 - b) * a + b * u]
                for v, b in zip(r["base"], weights, strict=True)
            ]
            np.testing.assert_allclose(r["p"], vals, atol=7e-13, rtol=0)
            a, b = r["p"]
            flags = ("P" if a[2] > 0.5 else "") + ("B" if a[0] > 0.5 else "")
            flags += ("C" if a[2] > 0.5 else "") + ("D" if b[2] > 0.5 else "")
            assert r["actions"] == flags
            acts[t, k] = flags
    assert not rows and not logged


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_price_stack():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in GROUPS:
            keys = g["groups"][group]
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            seq, acts = all_turns(g, s, keys, fs)
            q = doc["publication_proxy"][s][group]
            rebuild(s, g, fs, prices, dates, truth, keys, donors, q, acts)
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[tag]
                check_scores(v["scores"], batch, keys, fs, s, truth, acts)
                rows = [r for r in q["ledger"] if r["origin"] in batch and r["p"]]
                check_risk(rows, v["risk"])
                for mode in ("changes", "outside"):
                    part = [
                        r
                        for r in rows
                        if mode == "changes" or r["origin"][:7] != "2021-07"
                    ]
                    assert v[mode]["n"] == len(part)
                    for name, flags in (("both", "PB"), ("old", "B"), ("new", "P")):
                        cells = [
                            r
                            for r in part
                            if set(r["actions"]) & set("PB") == set(flags)
                        ]
                        assert v[mode][name] == [
                            len(cells),
                            sum(r["net"] for r in cells),
                        ]
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
