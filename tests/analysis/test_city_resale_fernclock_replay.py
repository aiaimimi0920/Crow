"""Check both chronological masks and substitute training vintages one step at a time."""

from collections import defaultdict

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_fernfold_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernfold_replay import SHA as PARENT_SHA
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

LAST = "city-resale-fernclock-20261216-v1.json"
SHA = "87598b078ed7dff27b90aba96d3563d7422b4188538ccedf1cea0336e26ff6b5"


def fit(g, s, fs, dates, prices, donors, members, truth):
    feat = vectors(g, s, fs, prices, dates, donors, members)
    pool = defaultdict(list)
    windows = {w["origin"]: w for w in g["windows"]}
    for (t, k), bits in feat.items():
        if k in donors:
            pool[t].append((bits, target(fs[s, t, k]["R"], truth[t, k])))

    def predict(w, bits):
        eligible = [u for u in pool if ix(u) + 6 < ix(w["reference_month"])]
        for u in eligible:
            assert windows[u]["issued_on"] < w["issued_on"]
            assert all(dates[j] < w["issued_on"] for j in range(ix(u) + 1, ix(u) + 7))
        rows = [(x, 1 / len(pool[u]), v) for u in eligible for x, v in pool[u]]
        p = probability(rows, bits) if len(eligible) >= 12 else None
        return len(eligible), max(eligible, default=None), p

    return predict


def verify_clock(r, w, versions):
    for name, fn in zip(("own", "alt"), versions, strict=True):
        n, last, p = fn(w, r["bits"])
        snap = r[name]
        assert (n, last) == (snap["months"], snap["last"])
        if p is None:
            assert snap["p"] is None
        else:
            np.testing.assert_allclose(snap["p"], p, atol=6e-13, rtol=0)
    own = r["own"]["p"]
    alt = r["alt"]["p"]
    if own is None or alt is None:
        assert r["p"] is None and r["actions"] == ""
        return
    np.testing.assert_allclose(r["p"], np.mean([own, alt], axis=0), atol=1e-12, rtol=0)
    a, b = own[0][2] > 0.5, alt[0][2] > 0.5
    flags = "PBC" if a and b else "B" if b else ""
    if own[1][2] > 0.5 and alt[1][2] > 0.5:
        flags += "D"
    assert r["actions"] == flags


def verify_trace(trace, common, fn, initial, revision):
    want = {}
    for key, (a, b) in common.items():
        if a["p"] and b["p"] and a["h"] == b["h"]:
            cases = [
                fn(w, x["bits"])[2][0, 2]
                for w, x in (
                    (initial[key[0]], a),
                    (revision[key[0]], a),
                    (revision[key[0]], b),
                )
            ]
            want[key] = [a["own"]["p"][0][2], *cases]
    assert len(want) == len(trace["rows"])
    for r in trace["rows"]:
        assert want[r["origin"], r["city"]] == pytest.approx(r["risks"], abs=6e-13)
    for i in range(4):
        assert trace["steps"][i] == totals(
            [
                common[key][1]
                for key, probs in want.items()
                if round(float(probs[i]), 12) > 0.5
            ]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_fernclock():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    results = doc["publication_proxy"]
    windows = {s: {w["origin"]: w for w in g["windows"]} for s, g in panel.items()}
    truth = {s: outcomes(s, g, prices, dates) for s, g in panel.items()}
    assert truth["initial"] == truth["revision"]
    for group in GROUPS:
        keys = panel["initial"]["groups"][group]
        donors = panel["initial"]["groups"][
            "market16" if group == "other48" else "other48"
        ]
        models = {
            s: fit(g, s, fs, dates, prices, donors, keys, truth[s])
            for s, g in panel.items()
        }
        lookup = {}
        both = []
        for s, o in (("initial", "revision"), ("revision", "initial")):
            g = panel[s]
            seq, acts = all_turns(g, s, keys, fs)
            feats = vectors(g, s, fs, prices, dates, donors, keys)
            q = results[s][group]
            rows = q["ledger"]
            both.extend(rows)
            lookup[s] = {(r["origin"], r["city"]): r for r in rows}
            assert len(rows) == len(lookup[s])
            assert lookup[s].keys() == {(t, k) for t, k in feats if k in keys}
            for (t, k), r in lookup[s].items():
                assert r["bits"] == feats[t, k]
                assert r["truth"] == target(fs[s, t, k]["R"], truth[s][t, k])
                assert r["net"] == -sign(fs[s, t, k]["R"] * truth[s][t, k])
                verify_clock(r, windows[s][t], [models[s], models[o]])
                acts[t, k] = r["actions"]
            for name, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                part = [r for r in rows if r["origin"] in batch]
                z = q[name]
                check_scores(z["scores"], batch, keys, fs, s, truth[s], acts)
                check_risk(part, z["risk"])
                for a in "PB":
                    assert totals([r for r in part if a in r["actions"]]) == [
                        z["audit"][a][j] for j in ("n", "net", "adverse")
                    ]
                for i, tag in enumerate(("neither", "other", "own", "both")):
                    assert z["contrast"][tag] == totals(
                        [
                            r
                            for r in part
                            if r["p"]
                            and (r["own"]["p"][0][2] > 0.5) == bool(i & 2)
                            and (r["alt"]["p"][0][2] > 0.5) == bool(i & 1)
                        ]
                    )
        a, b = lookup["initial"], lookup["revision"]
        common = {k: (a[k], b[k]) for k in a.keys() & b.keys()}
        verify_trace(
            results["revision"][group]["trace"],
            common,
            models["revision"],
            windows["initial"],
            windows["revision"],
        )
        for z in results.values():
            assert z[group]["paired"] == combine(both)
            assert z[group]["other"] == combine(
                [{**r, "actions": "P"} for r in both if "B" in r["actions"]]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
