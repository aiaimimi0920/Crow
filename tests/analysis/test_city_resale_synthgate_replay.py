"""Brute force a separate history for each forecast; no incremental queue or rolling sums."""

from collections import defaultdict
from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_synthbase_replay import (
    MIRROR,
    SPAN,
    cap_values,
    check_scores,
    combine,
    outside,
)
from tests.analysis.test_city_resale_synthflow_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthflow_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_synthfold_replay import LAST as FOLD
from tests.analysis.test_city_resale_synthfold_replay import SHA as FOLD_SHA
from tests.analysis.test_city_resale_synthshock_replay import LAST as SHOCK
from tests.analysis.test_city_resale_synthshock_replay import SHA as SHOCK_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-synthgate-20261216-v1.json"
SHA = "fe54612222371bd1d7b83a9ee9775f2f2d1beaa001573471e391d683ffef0906"


def selected(z):
    return {
        (r["origin"], r["city"])
        for a in GROUPS
        for r in z[a]["ledger"]
        if "P" in r["actions"]
    }


def fit(j, ref, issued, donors, pool, dates, prices):
    eligible = defaultdict(list)
    for t, k in pool:
        if k == j[1] or k not in donors or ix(t) + 6 >= ref:
            continue
        periods = range(ix(t) + 1, ix(t) + 7)
        assert all(dates[i] < issued for i in periods)
        eligible[t].append(sign(prod(prices[i][k] for i in periods) - 1000**6))
    series = {ix(t): Fraction(sum(v), len(v)) for t, v in eligible.items()}
    net = sum(series.values(), Fraction())
    low = net
    if series:
        low = min(
            sum(
                (v for n, v in series.items() if n < start or n >= start + 6),
                Fraction(),
            )
            for start in range(min(series) - 6, max(series) + 1)
        )
    # Interval scheduling from the latest origin gives the same maximum count.
    count = 0
    last = ref
    for t in sorted(series, reverse=True):
        if last - t >= 6:
            count += 1
            last = t
    state = "short" if count < 3 else "unstable" if low <= 0 else "ready"
    return {
        "net": float(net),
        "low": float(low),
        "spaced": count,
        "n": len(series),
        "end": max(eligible, default=None),
        "state": state,
    }


def extra_stats(q, rows, seq):
    for tag in ("all", "recent", "late", "outside", "other"):
        z = q[tag]
        part = [
            r
            for r in rows
            if (tag != "recent" or r["origin"] >= seq[-70])
            and (tag != "late" or r["origin"] >= seq[-52])
            and (tag != "outside" or outside(r["origin"]))
            and (tag != "other" or r["city"] != "北京")
        ]
        assert z["overlap"] == sum(r["fixed"] and r["candidate"] for r in part)
        extra = [r for r in part if not r["fixed"]]
        for key, v in z["flow"].items():
            ys = [r["net"] for r in extra if r["fit"]["P"]["state"] == key]
            assert v == [len(ys), sum(ys)]
        for a, audit in z["extra"].items():
            batch = [r for r in extra if a in r["actions"]]
            assert audit["n"] == len(batch) and audit["net"] == sum(
                r["net"] for r in batch
            )
            assert audit["adverse"] == sum(r["adverse"] for r in batch)
            assert audit["early"] == sum(
                r["net"] for r in batch if r["origin"] < seq[-5]
            )
            assert audit["drop_city"] == min(
                sum(r["net"] for r in batch if r["city"] != k)
                for k in {None, *(r["city"] for r in batch)}
            )
            assert audit["drop_six"] == min(
                sum(r["net"] for r in batch if not start <= ix(r["origin"]) < start + 6)
                for start in range(ix(seq[0]) - 6, ix(seq[-1]) + 1)
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthgate():
    doc = load(LAST, SHA)
    for name, digest in ((PARENT, PARENT_SHA), (FOLD, FOLD_SHA), (SHOCK, SHOCK_SHA)):
        assert doc["inputs"][name] == digest

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    fold, shock, mirror, span = map(read, (FOLD, SHOCK, MIRROR, SPAN))
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        full = set(g["groups"]["other48"])
        simple = set(g["groups"]["market16"])
        fixed = selected(fold[s])
        new = selected(shock[s])
        clock = {w["origin"]: w for w in g["windows"]}
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert rows.keys() == {j for j in fixed | new if j[1] in keys} and len(
                rows
            ) == len(q["ledger"])
            for j, v in values.items():
                v["fold"] = v["shock"] = v["cap"]
                if j not in rows:
                    continue
                r = rows[j]
                t, k = j
                w = clock[t]
                ref = ix(t) - (2 if s == "initial" else 1)
                assert w["issued_on"] == r["issued"] and ix(r["month"]) == ref == ix(
                    w["reference_month"]
                )
                assert (
                    r["stage"] == s
                    and r["fixed"] == (j in fixed)
                    and r["candidate"] == (j in new)
                )
                assert r["R"] == v["R"] and r["cap"] == v["cap"] < 0
                value = min(-v["R"] / 2, -v["cap"])
                assert value == r["value"] and sign(truth[j]) == r["net"]
                assert (
                    sign(
                        prod(2 * prices[u][k] - 1 for u in range(ix(t) + 1, ix(t) + 7))
                        - 2000**6
                    )
                    == r["adverse"]
                )
                if j in fixed:
                    assert r["fit"] is None
                    flags = "PBCD"
                    v["fold"] = value
                else:
                    fits = {
                        a: fit(
                            j, ref, w["issued_on"], donors, new - fixed, dates, prices
                        )
                        for a, donors in (
                            ("P", simple if k in simple else full),
                            ("C", full),
                            ("D", simple | full),
                        )
                    }
                    assert fits == r["fit"]
                    flags = "".join(
                        a for a in "PBCD" if a == "B" or fits[a]["state"] == "ready"
                    )
                if j in new:
                    v["shock"] = value
                assert flags == r["actions"]
                for a in flags:
                    v[a] = value
            check_scores(q, seq, keys, values, truth, rows)
            extra_stats(q, list(rows.values()), seq)
            pairs[group].extend(rows.values())
    for group, rows in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
            assert z[group]["increment"] == combine([r for r in rows if not r["fixed"]])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
