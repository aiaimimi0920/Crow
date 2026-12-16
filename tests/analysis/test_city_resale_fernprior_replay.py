"""Rebuild the four risks from donor-only row masks and independent calendar checks."""

from collections import defaultdict
from itertools import product

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_fernjack_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernjack_replay import SHA as PARENT_SHA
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
    target,
    vectors,
)

LAST = "city-resale-fernprior-20261216-v1.json"
SHA = "a603524d2687b888963711ca9099f325353e77507c81473c4deba0e811f9ade4"


def evaluate(feats, donors, fs, s, truth, dates, w, r, earlier):
    key = (r["origin"], r["city"])
    assert feats[key] == r["bits"]
    m = ix(w["reference_month"])
    eligible = defaultdict(list)
    for (u, k), bits in feats.items():
        if k in donors and ix(u) + 6 < m:
            eligible[u].append((bits, target(fs[s, u, k]["R"], truth[u, k])))
    for t in eligible:
        assert max(dates[n] for n in range(ix(t) + 1, ix(t) + 7)) < w["issued_on"]
    v = r["estimate"]
    if len(eligible) < 12:
        assert v is None and not r["actions"]
        return

    def fit(rows):
        items = [(1 / len(rows[t]), x, y) for t in rows for x, y in rows[t]]
        wt = np.asarray([j[0] for j in items])
        same = np.asarray([j[1] for j in items]) == feats[key]
        y = np.asarray([j[2] for j in items])
        prior = np.average(y, weights=wt, axis=0)
        masks = np.asarray(
            [
                same[:, i] & same[:, j] & same[:, k]
                for i, j, k in product(range(3), range(3, 6), range(6, 9))
            ]
        )
        n = masks @ wt
        success = masks @ (y * wt[:, None])

        def score(q):
            return ((success + 2 * q) / (n[:, None] + 2)).mean(axis=0)

        return prior, score, success[:, 0].sum() / n.sum() if n.sum() else None

    q, score, pooled = fit(eligible)
    for name, z in (("base", q), ("neutral", 0.5), ("floor", 0)):
        np.testing.assert_allclose(v[name], score(z), atol=6e-13, rtol=0)
    if pooled is None:
        assert v["pooled"] is None
    else:
        assert v["pooled"] == pytest.approx(pooled, abs=6e-13)
    a, b = v["base"], v["neutral"]
    flags = "PBC" if min(a[0], b[0]) > 0.5 else "B" if b[0] > 0.5 else ""
    assert r["actions"] == flags + ("D" if a[1] > 0.5 and b[1] > 0.5 else "")
    prev = {
        t: records
        for t, records in eligible.items()
        if ix(t) + 6 < ix(earlier["reference_month"])
    }
    if len(prev) < 12 or len(prev) == len(eligible):
        assert v["new"] is None
        return
    assert s == "revision"
    old, f, _ = fit(prev)
    x, y, z, w = f(old)[0], f(q)[0], score(old)[0], score(q)[0]
    trace = v["new"]
    np.testing.assert_allclose(trace["grid"], [x, y, z, w], atol=6e-13, rtol=0)
    assert trace["prior"] == pytest.approx((y - x + w - z) / 2, abs=2e-12)
    assert trace["leaf"] == pytest.approx((z - x + w - y) / 2, abs=2e-12)


def audit(rows, report):
    bins = defaultdict(list)
    for r in rows:
        v = r["estimate"]
        if v is None:
            continue
        a, b = v["base"][0] > 0.5, v["neutral"][0] > 0.5
        bins[("both" if b else "old") if a else ("neutral" if b else "neither")].append(
            r
        )
        if v["floor"][0] > 0.5:
            bins["floor"].append(r)
        if v["new"]:
            bins["arrival"].append(r)
            a, b, c, d = v["new"]["grid"]
            if d <= 0.5 < a:
                bins["exit"].append(r)
            if a <= 0.5 < d:
                bins["enter"].append(r)
                tag = (
                    ("either" if c > 0.5 else "prior")
                    if b > 0.5
                    else ("leaf" if c > 0.5 else "joint")
                )
                bins[tag].append(r)
    for name, values in report.items():
        assert values == totals(bins[name])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_prior_swap():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    results = doc["publication_proxy"]
    joint = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        windows = {w["origin"]: w for w in g["windows"]}
        for group in GROUPS:
            keys = g["groups"][group]
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            feats = vectors(g, s, fs, prices, dates, donors, keys)
            seq, acts = all_turns(g, s, keys, fs)
            q = results[s][group]
            rows = q["ledger"]
            assert {(r["origin"], r["city"]) for r in rows} == {
                key for key in feats if key[1] in keys
            }
            for r in rows:
                t, k = r["origin"], r["city"]
                w = windows[t]
                earlier = (
                    panel["initial"]["windows"][list(windows).index(t)]
                    if s == "revision"
                    else panel["revision"]["windows"][list(windows).index(t) - 1]
                )
                assert earlier["issued_on"] < w["issued_on"]
                evaluate(feats, donors, fs, s, truth, dates, w, r, earlier)
                acts[t, k] = r["actions"]
            joint[group].extend(rows)
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[tag]
                part = [r for r in rows if r["origin"] in batch]
                check_scores(v["scores"], batch, keys, fs, s, truth, acts)
                check_risk(part, v["risk"])
                audit(part, v["audit_prior"])
    for group, rows in joint.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
            assert z[group]["neutral"] == combine(
                [{**r, "actions": "P"} for r in rows if "B" in r["actions"]]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
