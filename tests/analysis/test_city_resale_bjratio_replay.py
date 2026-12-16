"""Reproduce the two expanding references, rebuilding history after source removal."""

from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_bjhalf_replay import (
    LAST as PARENT,
)
from tests.analysis.test_city_resale_bjhalf_replay import (
    ROOT,
    context,
    durations,
    ix,
    load,
    outcomes,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_bjhalf_replay import (
    SHA as PARENT_SHA,
)

LAST = "city-resale-bjratio-20261216-v1.json"
SHA = "8b9029c8b93ca9ef370a004d2fa08ecb3cb48c1a39ddc695a7acf14d0c5694c4"


def ratio(t, r):
    front, back, _ = durations(ix(t) - 1)
    e = r["early"]
    result = []
    for days in (7, 5):
        d = sum(v.weekday() < days for v in front)
        n = sum(v.weekday() < days for v in back)
        result.append([Fraction(total - e, n) / Fraction(e, d) for total in r["full"]])
    return result


def middle(xs):
    ordered = sorted(xs)
    k = len(xs)
    return (ordered[(k - 1) // 2] + ordered[k // 2]) / 2


def to_list(seq):
    return [[list(n.as_integer_ratio()) for n in pair] for pair in seq]


def predict(g, values):
    rows = {}
    for w in g["windows"]:
        t = w["origin"]
        if t not in values:
            continue
        earlier = sorted(k for k in values if k < t)
        if len(earlier) < 3:
            continue
        base = [ratio(k, values[k]) for k in earlier]
        now = ratio(t, values[t])
        center = []
        votes = []
        for i, col in enumerate(now):
            bounds = [middle([x[i][j] for x in base]) for j in (0, 1)]
            center.append(bounds)
            flags = {sign(a - b) for a in col for b in bounds}
            votes.append(flags.pop() if len(flags) == 1 else 0)
        p = votes[0] if votes[0] == votes[1] else 0
        d = p if all(sign(n - 1) == p for pair in now for n in pair) else 0
        signals = [p, *votes, d]
        f = w["cities"]["北京"]["forecast_pct"]["A"]
        act = "".join(k for k, v in zip("PBCD", signals, strict=True) if v * f < 0)
        rows[t] = {
            "北京": {
                "actions": act,
                "earlier": earlier,
                "signals": signals,
                "current": to_list(now),
                "center": to_list(center),
                "explicit": values[t]["explicit"],
            }
        }
    return rows


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_expanding_schedule():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    snaps, dates, prices, panel = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        main = doc["publication_proxy"][stage]
        for original, z in [(False, main), (True, main["original"])]:
            values = {
                t: r
                for t, r in snaps.items()
                if r["full"] and not (original and r["added"][0])
            }
            rows = predict(g, values)
            assert z["rows"] == rows
            verify_stats(z, g, labels, rows)
            for name, q in z["parts"].items():
                n = 0
                scores = []
                for a, b in zip(
                    panel["initial"]["windows"],
                    panel["revision"]["windows"],
                    strict=True,
                ):
                    t = a["origin"]
                    if t not in rows:
                        continue
                    y = sign(labels[t, "北京"])
                    h, j = [
                        sign(w["cities"]["北京"]["forecast_pct"]["A"]) for w in (a, b)
                    ]
                    flags = {
                        "early": t[:4] < "2015",
                        "late": t[:4] >= "2015",
                        "dated": values[t]["explicit"],
                        "both_wrong": h == j == -y,
                    }
                    if not flags[name]:
                        continue
                    n += 1
                    if "P" in rows[t]["北京"]["actions"]:
                        f = h if stage == "initial" else j
                        k = prod(2 * prices[ix(t) + d]["北京"] + f for d in range(1, 7))
                        scores.append((-f * y, -f * sign(k - 2000**6)))
                assert n == q["support"]
                assert q["action"]["n"] == len(scores)
                assert q["action"]["net"] == sum(s[0] for s in scores)
                assert q["action"]["adverse"] == sum(s[1] for s in scores)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
