"""Refit signed residuals on the previously verified donor trace by matrix regression."""

from collections import Counter, defaultdict

import numpy as np
import pytest

from tests.analysis.test_city_resale_fernpeer_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernpeer_replay import SHA as PARENT_SHA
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
)

LAST = "city-resale-fernslope-20261216-v1.json"
SHA = "1ca29fd8eac90ed3626f23385e13832351626c78430100cbed827c9ff0afafe5"


def check_row(r, old, trace, fs, s, truth, dates):
    for k in (
        "origin",
        "city",
        "bits",
        "h",
        "month",
        "issued",
        "rank",
        "net",
        "adverse",
        "R",
        "base",
    ):
        assert r[k] == old[k]
    m = ix(r["origin"]) - (2 if s == "initial" else 1)
    rows = [v for v in trace if ix(v[0]) + 6 < m]
    counts = Counter(t for t, *_ in rows)
    assert all(
        dates[i] < r["issued"] for t in counts for i in range(ix(t) + 1, ix(t) + 7)
    )
    assert (
        len(counts) == r["stack_months"]
        and max(counts, default=None) == r["stack_last"]
    )
    if len(counts) < 12:
        assert r["beta"] is r["p"] is None and not r["actions"]
        return
    x = np.array([(u - 0.5) / counts[t] ** 0.5 for t, k, p, u in rows])
    y = np.array(
        [
            (np.asarray(target(fs[s, t, k]["R"], truth[t, k])) - p) / counts[t] ** 0.5
            for t, k, p, u in rows
        ]
    )
    beta = np.linalg.lstsq(x[:, None], y, rcond=None)[0][0]
    np.testing.assert_allclose(r["beta"], beta, rtol=0, atol=1e-12)
    expected = np.asarray(old["p"])[:, [0, 2]]
    new = np.clip(expected[:, 0] + beta * (old["rank"] - 0.5), 0, 1)
    np.testing.assert_allclose(
        r["p"], np.column_stack([expected, new]), rtol=0, atol=7e-13
    )
    a, b = r["p"]
    assert r["actions"] == "".join(
        j for j, p in zip("PBCD", (a[2], a[0], a[2], b[2]), strict=True) if p > 0.5
    )


def check_counts(rows, stats):
    assert len(rows) == stats["n"]
    assert len({r["origin"] for r in rows}) == stats["months"]
    for name, flags in (("both", "PB"), ("new", "P"), ("old", "B")):
        selected = [r for r in rows if set(r["actions"]) & set("PB") == set(flags)]
        assert stats[name] == [len(selected), sum(r["net"] for r in selected)]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_signed_slope():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    parent = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in GROUPS:
            keys = g["groups"][group]
            seq, acts = all_turns(g, s, keys, fs)
            q = doc["publication_proxy"][s][group]
            prev = parent["publication_proxy"][s][group]
            for r, a in zip(q["ledger"], prev["ledger"], strict=True):
                check_row(r, a, prev["donor_predictions"], fs, s, truth, dates)
                acts[r["origin"], r["city"]] = r["actions"]
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[tag]
                check_scores(v["scores"], batch, keys, fs, s, truth, acts)
                assert v["scores"]["B"] == prev[tag]["scores"]["B"]
                rows = [r for r in q["ledger"] if r["origin"] in batch and r["p"]]
                check_risk(rows, v["risk"])
                check_counts(rows, v["changes"])
                check_counts(
                    [r for r in rows if r["origin"][:7] != "2021-07"], v["outside"]
                )
                for name, sign in (("positive", 1), ("negative", -1), ("zero", 0)):
                    check_counts(
                        [r for r in rows if np.sign(r["beta"][0]) == sign],
                        v["signed"][name],
                    )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None


def split_month(batch):
    """Project x onto month, within-month direction, and within-direction city."""
    x, residual, side = np.asarray(batch).T
    level = np.full_like(x, x.mean())
    grouped = np.array([x[side == d].mean() for d in side])
    components = np.stack((level, grouped - level, x - grouped))
    return np.r_[x @ x, components @ residual] / len(x)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_posthoc_partition_of_signed_slope():
    parent = load(PARENT, PARENT_SHA)["publication_proxy"]
    result = load(LAST, SHA)["publication_proxy"]
    last_primary = {
        "initial": [-0.128070, -0.136458, 0.020564],
        "revision": [-0.134845, -0.072020, 0.032749],
    }
    for stage, z in parent.items():
        for group in GROUPS:
            pool = "market16" if group == "other48" else "other48"
            actual = {(r["origin"], r["city"]): r for r in z[pool]["ledger"]}
            batches = defaultdict(list)
            for t, k, p, rank in z[group]["donor_predictions"]:
                a = actual[t, k]
                batches[t].append((rank - 0.5, a["truth"][0] - p[0], a["h"]))
            parts = {t: split_month(b) for t, b in batches.items()}
            snapshots = []
            for r in result[stage][group]["ledger"]:
                if r["beta"] is None:
                    continue
                included = [v for t, v in parts.items() if ix(t) + 6 < ix(r["month"])]
                assert len(included) == r["stack_months"]
                sums = np.sum(included, axis=0)
                pieces = sums[1:] / sums[0]
                assert pieces.sum() == pytest.approx(r["beta"][0], abs=1e-12)
                snapshots.append(pieces)
            assert snapshots[-1][2] > 0 and snapshots[-1].sum() < 0
            if group == "primary":
                assert snapshots[-1] == pytest.approx(last_primary[stage], abs=5e-7)
                assert sum(x[2] < 0 for x in snapshots) == (
                    10 if stage == "initial" else 0
                )
