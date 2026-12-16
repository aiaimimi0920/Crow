"""Independent equal-panel checks using donor masks, ridge matrices and integer votes."""

from collections import defaultdict
from math import prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_fernblock_replay import (
    LAST as PARENT,
)
from tests.analysis.test_city_resale_fernblock_replay import (
    SHA as PARENT_SHA,
)
from tests.analysis.test_city_resale_fernblock_replay import (
    check_contrast,
    check_counts,
    design,
    fitting,
)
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

LAST = "city-resale-fernpanel-20261216-v1.json"
SHA = "d406245d2d3961ed3a7ea4b3ec389d0932d3b21ce073e2908036e3269e011cfd"


def check_fold(s, g, z, fs, dates, prices, truth, name, donors):
    keys = [c for pool in GROUPS for c in g["groups"][pool] if c not in donors]
    evidence = z["evidence"][name]
    trace = evidence["trace"]
    active = fitting(evidence, trace, g, s, dates, fs, truth, donors)
    issued = {(t, k): (p, u) for t, k, p, u in trace}
    assert len(issued) == len(trace)
    rows = {
        (r["origin"], r["city"]): r
        for pool in GROUPS
        for r in z[pool]["ledger"]
        if name in r["folds"]
    }
    feats = vectors(g, s, fs, prices, dates, donors, keys)
    pool = defaultdict(list)
    for w in g["windows"][20:]:
        t = w["origin"]
        m = ix(w["reference_month"])
        assert dates[m] <= w["issued_on"] < dates[m + 1]
        ticks = {
            k: prod(prices[j][k] for j in range(m - 2, m + 1)) for k in keys + donors
        }
        valid = [u for u in pool if ix(u) + 6 < m]
        assert all(
            dates[j] < w["issued_on"]
            for u in valid
            for j in range(ix(u) + 1, ix(u) + 7)
        )
        records = [(bits, 1 / len(pool[u]), y) for u in valid for bits, y in pool[u]]
        memo = {}
        for k in donors + keys:
            if (t, k) not in feats:
                continue
            d = sign(fs[s, t, k]["R"])
            bits = tuple(feats[t, k])
            u = (1 + mean(d * sign(ticks[c] - ticks[k]) for c in donors if c != k)) / 2
            if len(valid) >= 12 and bits not in memo:
                memo[bits] = probability(records, bits)
            p = memo.get(bits)
            if k in donors:
                pool[t].append((bits, target(fs[s, t, k]["R"], truth[t, k])))
                if p is not None:
                    base, rank = issued.pop((t, k))
                    np.testing.assert_allclose(base, p[:, 2], atol=6e-13, rtol=0)
                    assert rank == pytest.approx(u, abs=1e-15)
                continue
            r = rows.pop((t, k))
            a = r["folds"][name]
            assert r["h"] == d and r["issued"] == w["issued_on"]
            assert r["net"] == -d * sign(truth[t, k])
            assert a["rank"] == pytest.approx(u, abs=1e-15)
            x = design(active[t] + [(d, u - 0.5)])[-1]
            assert a["peer_turns"] == len(active[t])
            np.testing.assert_allclose(a["components"], [*x, x.sum()], atol=1e-14)
            if p is None:
                assert a["base"] is None
            else:
                np.testing.assert_allclose(a["base"], p, atol=6e-13, rtol=0)
            b = r["block"]
            assert b[5:] in ("01", "07") and 0 <= ix(t) - ix(b) < 6
            beta = evidence["fits"][b]["coef"]
            if beta is None:
                assert a["p"] is a["aux"] is None
                continue
            v = np.asarray(beta)
            base = np.asarray(a["base"])[:, 2]
            expected = np.column_stack([base, base + x.sum() * v[3], base + x @ v[:3]])
            np.testing.assert_allclose(
                a["p"], np.clip(expected, 0, 1), atol=7e-13, rtol=0
            )
            for arm, j in (("raw", []), ("common", [0, 1]), ("city", [2])):
                assert (
                    abs(a["aux"][arm] - np.clip(base[0] + x[j] @ v[j, 0], 0, 1)) < 7e-13
                )
    assert not issued and not rows


def check_match(rows, v):
    same = [r for r in rows if "simple" in r["folds"] and r["folds"]["simple"]["p"]]
    if not same:
        assert v is None
        return
    assert len(same) == v["n"]
    for name in ("single", "simple", "ensemble"):
        report = v[name]
        errors = defaultdict(list)
        hit = defaultdict(float)
        totals = np.zeros(4)
        for r in same:
            probs = [
                a["p"][0][2]
                for i, a in r["folds"].items()
                if (i == "simple") == (name == "simple")
            ]
            if name == "ensemble":
                probs = [mean(probs)]
            t = r["origin"]
            errors[t].append(mean((x - r["truth"][0]) ** 2 for x in probs))
            freq = mean(float(x > 0.5) for x in probs)
            hit[t] += freq * r["net"]
            totals += freq * np.array([1, r["net"], r["adverse"], r["delta"]])
        assert report["net_by_month"] == pytest.approx(dict(hit))
        assert report["per_panel"] == pytest.approx(totals)
        assert report["month"] == pytest.approx(mean(map(mean, errors.values())))
        assert report["row"] == pytest.approx(
            mean(x for b in errors.values() for x in b)
        )


def votes(r, folds):
    assert set(r["folds"]) == {
        name for name, keys in folds.items() if r["city"] not in keys
    }
    data = [x for j, x in r["folds"].items() if j != "simple"]
    if any(a["p"] is None for a in data):
        assert r["p"] is r["aux"] is None
        return ""
    np.testing.assert_allclose(
        r["p"], np.mean([a["p"] for a in data], axis=0), atol=1e-15, rtol=0
    )
    for key in ("raw", "common", "city"):
        assert r["aux"][key] == mean(a["aux"][key] for a in data)
    return "".join(
        f
        for f, i, j in (("P", 0, 2), ("B", 0, 1), ("C", 0, 2), ("D", 1, 2))
        if sum(round(a["p"][i][j] * 10**12) for a in data) > len(data) * 5 * 10**11
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_fixed_panels():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        folds = {str(i): sorted(g["groups"]["other48"])[i::3] for i in range(3)}
        folds["simple"] = sorted(g["groups"]["market16"])
        assert z["folds"] == folds
        for name, donors in folds.items():
            check_fold(s, g, z, fs, dates, prices, truth, name, donors)
        for group in GROUPS:
            q = z[group]
            keys = g["groups"][group]
            seq, acts = all_turns(g, s, keys, fs)
            for r in q["ledger"]:
                flags = votes(r, folds)
                assert flags == r["actions"]
                acts[r["origin"], r["city"]] = flags
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[tag]
                check_scores(v["scores"], batch, keys, fs, s, truth, acts)
                rows = [r for r in q["ledger"] if r["origin"] in batch and r["p"]]
                check_risk(rows, v["risk"])
                check_counts(rows, v["changes"])
                check_contrast(rows, v["contrast"])
                check_match(rows, v["matched"])
                outside = [r for r in rows if r["origin"][:7] != "2021-07"]
                check_counts(outside, v["outside"])
                check_match(outside, v["excluded"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
