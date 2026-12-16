"""Verify calibration against full design matrices with explicit ridge pseudo-rows."""

from collections import defaultdict

import numpy as np
import pytest

from tests.analysis.test_city_resale_fernpeer_replay import LAST as PEER
from tests.analysis.test_city_resale_fernpeer_replay import SHA as PEER_SHA
from tests.analysis.test_city_resale_fernslope_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernslope_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fernslope_replay import check_counts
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
    sign,
    target,
)

LAST = "city-resale-fernblock-20261216-v1.json"
SHA = "3e3ee344f38a7080e20ecf2ac44c52e2106c385431fca1595d0d6d0158b452fb"


def design(rows):
    d, x = np.asarray(rows).T
    means = np.array([x[d == h].mean() for h in d])
    return np.column_stack([np.full_like(x, x.mean()), means - x.mean(), x - means])


def regress(samples):
    x = np.vstack([a / len(a) ** 0.5 for a, b in samples])
    y = np.vstack([b / len(b) ** 0.5 for a, b in samples])

    def ridge(z):
        k = z.shape[1]
        return np.linalg.lstsq(
            np.vstack([z, 0.5 * np.eye(k)]),
            np.vstack([y, np.zeros((k, 2))]),
            rcond=None,
        )[0]

    return np.vstack([ridge(x), ridge(x.sum(axis=1, keepdims=True))])


def fitting(q, trace, g, s, dates, fs, truth, donors):
    points = defaultdict(list)
    diffs = defaultdict(list)
    for t, k, p, u in trace:
        assert k in donors
        f = fs[s, t, k]["R"]
        points[t].append((sign(f), u - 0.5))
        diffs[t].append(np.array(target(f, truth[t, k])) - p)
    matrices = {t: (design(data), np.vstack(diffs[t])) for t, data in points.items()}
    for b, v in q["fits"].items():
        w = next(w for w in g["windows"] if w["origin"][:7] == b)
        m = ix(w["origin"]) - (2 if s == "initial" else 1)
        assert v["issued"] == w["issued_on"] and ix(v["ref"]) == m
        assert dates[m] <= v["issued"] < dates[m + 1]
        valid = [t for t in matrices if ix(t) + 6 < m]
        assert (len(valid), max(valid, default=None)) == (v["n"], v["last"])
        assert all(
            dates[j] < v["issued"] for t in valid for j in range(ix(t) + 1, ix(t) + 7)
        )
        if len(valid) < 12:
            assert v["coef"] is None
        else:
            expected = regress([matrices[t] for t in valid])
            np.testing.assert_allclose(v["coef"], expected, rtol=0, atol=1e-12)
    return points


def check_predictions(q, points, orig, acts):
    for r, a in zip(q["ledger"], orig, strict=True):
        for k in (
            "origin",
            "city",
            "R",
            "h",
            "net",
            "delta",
            "adverse",
            "base",
            "rank",
            "truth",
        ):
            assert r[k] == a[k]
        t = r["origin"]
        b = r["block"]
        assert b[5:] in ("01", "07") and 0 <= ix(t) - ix(b) < 6
        coeff = q["fits"][b]["coef"]
        assert r["peer_turns"] == len(points[t])
        x = design(points[t] + [(r["h"], r["rank"] - 0.5)])[-1]
        np.testing.assert_allclose(r["components"], [*x, x.sum()], atol=1e-14)
        if coeff is None:
            assert not r["actions"] and r["p"] is r["aux"] is None
            continue
        w = np.asarray(coeff)
        raw = np.asarray(a["base"])[:, 2]
        risks = np.column_stack([raw, raw + x.sum() * w[3], raw + x @ w[:3]])
        np.testing.assert_allclose(r["p"], np.clip(risks, 0, 1), rtol=0, atol=6e-13)
        for arm, j in (("raw", []), ("common", [0, 1]), ("city", [2])):
            p = np.clip(raw[0] + x[j] @ w[j, 0], 0, 1)
            assert abs(r["aux"][arm] - p) < 6e-13
        p, d = r["p"]
        flags = "".join(
            key
            for key, v in zip("PBCD", (p[2], p[1], p[2], d[2]), strict=True)
            if v > 0.5
        )
        assert flags == r["actions"]
        acts[t, r["city"]] = flags


def check_contrast(rows, v):
    def totals(selected):
        return [
            len(selected),
            *(sum(r[k] for r in selected) for k in ("net", "adverse", "delta")),
        ]

    for name in ("raw", "city", "common"):
        assert v["aux"][name] == pytest.approx(
            totals([r for r in rows if r["aux"][name] > 0.5])
        )
    assert set(v["blocks"]) == {r["block"] for r in rows}
    diff = []
    for b, entries in v["blocks"].items():
        for a in "PB":
            selected = [r for r in rows if r["block"] == b and a in r["actions"]]
            assert entries[a] == pytest.approx(totals(selected))
        diff.append(entries["P"][1] - entries["B"][1])
    assert v["drop_best"] == sum(diff) - max([0, *diff])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_block_ridge():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["inputs"][PEER] == PEER_SHA
    peers = load(PEER, PEER_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in GROUPS:
            q = doc["publication_proxy"][s][group]
            prev = peers[s][group]
            keys = g["groups"][group]
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            assert not set(keys) & set(donors)
            seq, acts = all_turns(g, s, keys, fs)
            points = fitting(
                q, prev["donor_predictions"], g, s, dates, fs, truth, donors
            )
            check_predictions(q, points, prev["ledger"], acts)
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
                check_counts(
                    [r for r in rows if r["origin"][:7] != "2021-07"], v["outside"]
                )
                check_contrast(rows, v["contrast"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
