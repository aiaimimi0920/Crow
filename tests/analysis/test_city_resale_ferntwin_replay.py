"""Recompute each clock and risk after swapping only the donor side of each fold."""

from collections import defaultdict
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_fernpanel_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernpanel_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fernpanel_replay import check_counts, check_fold
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    all_turns,
    check_risk,
    check_scores,
    context,
    load,
    outcomes,
    plans,
)

LAST = "city-resale-ferntwin-20261216-v1.json"
SHA = "77f999ca73df117032d7d16f7adb341ae3df94761a35aa4c406d1db6d2fbdc0a"
TWIN = "city-resale-votetwin-20261215-v1.json"


def check_versions(z, g, s, fs, truth, dates, prices, twin):
    folds = {str(i): sorted(g["groups"]["other48"])[i::3] for i in range(3)}
    assert z["folds"] == folds
    for arm in "LT":
        proxy = {"evidence": z["evidence"][arm]}
        for group in GROUPS:
            proxy[group] = {
                "ledger": [
                    {**r, "folds": r["versions"][arm]} for r in z[group]["ledger"]
                ]
            }
        for name, donors in folds.items():
            paired = fs.copy()
            for w, a in zip(g["windows"][19:], twin["windows"][19:], strict=True):
                for j in ("origin", "reference_month", "issued_on"):
                    assert a[j] == w[j]
                for k in donors:
                    key = s, w["origin"], k
                    f = a["cities"][k]["forecast_pct"]
                    assert w["cities"][k]["forecast_pct"]["L"] == f["L"]
                    paired[key] = {**fs[key], "R": f[arm]}
            check_fold(s, g, proxy, paired, dates, prices, truth, name, donors)


def rows_and_votes(q, prior, folds, acts):
    for r, a in zip(q["ledger"], prior["ledger"], strict=True):
        for j in (
            "city",
            "R",
            "origin",
            "month",
            "block",
            "net",
            "adverse",
            "truth",
            "delta",
        ):
            assert r[j] == a[j]
        assert r["original"] == ("P" in a["actions"])
        assert r["simple"] == a["folds"].get("simple", {}).get("p")
        inputs = {}
        for j in "LT":
            data = r["versions"][j]
            assert set(data) == {
                name for name, keys in folds.items() if r["city"] not in keys
            }
            inputs[j] = [v["p"] for v in data.values()]
        if a["p"] is None or any(p is None for cols in inputs.values() for p in cols):
            assert r["p"] is None and not r["actions"]
            continue
        expected = [np.array(a["p"])[:, 2]] + [
            np.array(inputs[j])[:, :, 2].mean(axis=0) for j in "TL"
        ]
        np.testing.assert_allclose(r["p"], np.array(expected).T, atol=1e-15, rtol=0)
        flags = ""
        for flag, j, i in (("P", "L", 0), ("B", "T", 0), ("C", "L", 0), ("D", "L", 1)):
            if sum(round(p[i][2] * 10**12) for p in inputs[j]) > 5 * 10**11 * len(
                inputs[j]
            ):
                flags += flag
        assert flags == r["actions"]
        acts[r["origin"], r["city"]] = flags


def check_compare(rows, v):
    def totals(data):
        return [
            len(data),
            *(sum(r[k] for r in data) for k in ("net", "adverse", "delta")),
        ]

    assert v["original"] == pytest.approx(totals([r for r in rows if r["original"]]))
    gains = defaultdict(int)
    for r in rows:
        gains[r["block"]] += r["net"] * (("P" in r["actions"]) - ("B" in r["actions"]))
    assert dict(gains) == v["blocks"] and v["drop_best"] == sum(gains.values()) - max(
        [0, *gains.values()]
    )
    for arm in "LT":
        n = net = 0
        for r in rows:
            fraction = mean(
                int(a["p"][0][2] > 0.5) for a in r["versions"][arm].values()
            )
            n += fraction
            net += fraction * r["net"]
        assert v[arm] == pytest.approx([len(rows), n, net])
    matched = [r for r in rows if r["simple"]]
    if not matched:
        assert v["common"] is None
        return
    flags = [
        (
            r["original"],
            "P" in r["actions"],
            "B" in r["actions"],
            r["simple"][0][2] > 0.5,
        )
        for r in matched
    ]
    matrix = np.array(
        [
            totals([r for f, r in zip(col, matched, strict=True) if f])
            for col in zip(*flags, strict=True)
        ]
    )
    assert v["common"]["n"] == len(matched)
    np.testing.assert_allclose(v["common"]["scores"], matrix, atol=1e-10)
    np.testing.assert_equal(v["common"]["diff"], -np.diff(matrix[:, 1]))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_same_city_twins():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    parent = load(PARENT, PARENT_SHA)["publication_proxy"]
    twin = load(TWIN, doc["inputs"][TWIN])["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        check_versions(z, g, s, fs, truth, dates, prices, twin[s])
        for group in GROUPS:
            keys = g["groups"][group]
            seq, acts = all_turns(g, s, keys, fs)
            q = z[group]
            rows_and_votes(q, parent[s][group], z["folds"], acts)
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
                check_compare(rows, v["compare"])
                outside = [r for r in rows if r["origin"][:7] != "2021-07"]
                check_counts(outside, v["outside"])
                check_compare(outside, v["excluded"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
