"""Independent reconstruction of the equal-sized donor fits and the common risk set."""

from collections import Counter, defaultdict
from fractions import Fraction

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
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
    reconstruct,
)
from tests.analysis.test_city_resale_turnfern_replay import LAST as PARENT
from tests.analysis.test_city_resale_turnfern_replay import SHA as PARENT_SHA

LAST = "city-resale-fernfold-20261216-v1.json"
SHA = "6f5f6901b51a6f2af18b6e50d9f6a94cf5500d5b79f813dc1ed7b21bfe3cbca1"


def above(values):
    return sum(Fraction(str(x)) for x in values) > Fraction(len(values), 2)


def check_comparison(v, rows):
    comp = v["comparison"]
    same = [r for r in rows if r["p"] and r["original"]]
    assert comp["n"] == len(same)
    monthly = []
    full = []
    votes = defaultdict(list)
    for t in sorted({r["origin"] for r in same}):
        batch = [r for r in same if r["origin"] == t]
        for r in batch:
            votes[str(sum(x["p"][0][2] > 0.5 for x in r["folds"].values()))].append(r)
        raw = [
            r
            for r in batch
            for j, x in r["folds"].items()
            if j != "simple" and x["p"][0][2] > 0.5
        ]
        full.extend(raw)
        monthly.append(
            [
                t,
                len(batch),
                totals(raw),
                totals([r for r in batch if r["original"][0][2] > 0.5]),
                totals([r for r in batch if "P" in r["actions"]]),
            ]
        )
    assert comp["months"] == monthly and comp["full_pooled"] == totals(full)
    for j in range(4):
        assert comp["votes"][str(j)] == totals(votes[str(j)])
    for name, summary in comp["models"].items():
        pool = same
        if name == "control":
            pool = [r for r in same if r["control"]["p"]]
            actions = [r for r in pool if r["control"]["p"][0][2] > 0.5]
        elif name == "full_mean":
            pool = [r for r in pool if "simple" in r["folds"]]
            actions = [
                r
                for r in pool
                if above([f["p"][0][2] for k, f in r["folds"].items() if k != "simple"])
            ]
        elif name in ("mean", "unanimous"):
            flag = "B" if name == "mean" else "P"
            actions = [r for r in pool if flag in r["actions"]]
        elif name == "original":
            actions = [r for r in pool if r["original"][0][2] > 0.5]
        else:
            pool = [r for r in pool if name in r["folds"]]
            actions = [r for r in pool if r["folds"][name]["p"][0][2] > 0.5]
        assert summary == [len(pool), *totals(actions)]
    for arm in "PB":
        active = [r for r in rows if arm in r["actions"]]
        assert totals(active) == [v["audit"][arm][k] for k in ("n", "net", "adverse")]
        if active:
            t = Counter(sorted(r["origin"] for r in active)).most_common(1)[0][0]
            assert v["crowded"][arm] == [
                t,
                totals([r for r in active if r["origin"] == t]),
                totals([r for r in active if r["origin"] != t]),
            ]
        else:
            assert v["crowded"][arm] is None


def check_row(r, templates):
    if "control" in r:
        ref = templates.pop("simple")
        assert (
            r["control"]["months"] == ref["months"]
            and r["control"]["last"] == ref["last"]
        )
        if ref["p"] is None:
            assert r["control"]["p"] is None
        else:
            np.testing.assert_allclose(r["control"]["p"], ref["p"], atol=6e-13, rtol=0)
    assert len(templates) == 3 and templates.keys() == r["folds"].keys()
    for name, v in templates.items():
        q = r["folds"][name]
        assert q["months"] == v["months"] and q["last"] == v["last"]
        if v["p"] is None:
            assert q["p"] is None
        else:
            np.testing.assert_allclose(q["p"], v["p"], atol=6e-13, rtol=0)
        for key in ("truth", "net", "adverse", "h", "R", "month", "issued", "stage"):
            assert r[key] == v[key]
    if any(v["p"] is None for v in templates.values()):
        assert r["p"] is None and not r["actions"]
        return
    x = np.asarray([v["p"] for v in templates.values()])
    np.testing.assert_allclose(r["p"], x.mean(axis=0), atol=6e-13, rtol=0)
    a = [v["p"][0][2] for v in r["folds"].values()]
    h = [v["p"][1][2] for v in r["folds"].values()]
    flags = set("PC" if all(p > 0.5 for p in a) else "")
    if above(a):
        flags.add("B")
    if min(h) > 0.5:
        flags.add("D")
    assert flags == set(r["actions"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_equal_donor_panels():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    original = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        folds = defaultdict(list)
        for i, k in enumerate(sorted(g["groups"]["other48"])):
            folds[str(i % 3)].append(k)
        folds["simple"] = sorted(g["groups"]["market16"])
        assert folds == results[s]["folds"]
        by_key = defaultdict(dict)
        for name, donors in folds.items():
            members = [k for a in GROUPS for k in g["groups"][a] if k not in donors]
            for key, v in reconstruct(
                s, g, fs, truth, dates, prices, members, donors
            ).items():
                by_key[key][name] = v
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            seq, acts = all_turns(g, s, keys, fs)
            previous = {
                (r["origin"], r["city"]): r["p"] for r in original[s][group]["ledger"]
            }
            for r in q["ledger"]:
                key = r["origin"], r["city"]
                check_row(r, by_key.pop(key))
                assert r["original"] == previous.pop(key)
                acts[key] = r["actions"]
            assert not previous
            groups[group].extend(q["ledger"])
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                part = [r for r in q["ledger"] if r["origin"] in batch]
                check_scores(q[tag]["scores"], batch, keys, fs, s, truth, acts)
                check_risk(part, q[tag]["risk"])
                check_comparison(q[tag], part)
        assert not by_key
    for group, rows in groups.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
            assert z[group]["mean"] == combine(
                [{**r, "actions": "P"} for r in rows if "B" in r["actions"]]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
