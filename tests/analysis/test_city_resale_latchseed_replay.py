"""Independent pooled-vintage simulation, with exact labels and new fold membership."""

from fractions import Fraction
from statistics import mean

import pytest

from tests.analysis.test_city_resale_alarmexit_replay import decisions, recreate
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_latchtransfer_replay import LAST as PARENT
from tests.analysis.test_city_resale_latchtransfer_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_latchtransfer_replay import vote
from tests.analysis.test_city_resale_votepair_replay import rebuild

LAST = "city-resale-latchseed-20261216-v1.json"
SHA = "7f58ee680aa80332383fc47ebc4f96837d7c6e662adc2c83b6857b610550c233"


def sample(g, moves, s, labels, z):
    result = []
    flow = {}
    for w in g["windows"]:
        t = w["origin"]
        values = []
        for tag in ("donors", "market16", "primary", "external"):
            counts = [0] * 4
            for k in g["groups"][tag]:
                b = moves.get(t, {}).get(k)
                if not b or b["full"] != -1:
                    continue
                counts[0] += 1
                if b["tick"] < 0:
                    continue
                counts[1] += 1
                counts[3] += int(b["L"] > 0 and b["A"] > 0)
                if b["T"] > 0:
                    counts[2] += 1
                    if tag == "donors":
                        x = Fraction(b["T"])
                        y = Fraction(labels[t, k])
                        d = abs(y + x / 2)
                        values.append(
                            (
                                int(y < 0) - int(y > 0),
                                abs(y - x) - d,
                                abs(y - x / 2) - d,
                            )
                        )
            if counts[0]:
                flow.setdefault(t, {})[tag] = counts
        if values:
            result.append(
                (
                    w["issued_on"],
                    t,
                    s,
                    w["reference_month"],
                    len(values),
                    [float(mean(v)) for v in zip(*values, strict=True)],
                )
            )
    assert flow == z["funnel"]
    return result


def gates(w, dates, pool, ref):
    valid = [
        r
        for r in sorted(pool)
        if ix(r[1]) + 6 < ix(w["reference_month"])
        and max(dates[ix(r[1]) + j] for j in range(1, 7)) < w["issued_on"]
    ]
    years = {r[1][:4] for r in valid}
    answers = {}
    for cut in years | {"all", "2014", "2021", "2023", "2014+2021"}:
        used = {}
        for _, t, s, month, n, values in valid:
            if t[:4] in cut.split("+") or month in used:
                continue
            if any(abs(ix(q["origin"]) - ix(t)) < 6 for q in used.values()):
                continue
            used[month] = {
                "origin": t[:7],
                "stage": s,
                "n": n,
                "mean": pytest.approx(values, abs=1e-10),
            }
        assert used == ref["lessons"][cut]
        answers[cut] = vote(ref["lessons"][cut], False)
    answers["stable"] = all(answers[y] for y in years | {"all"})
    assert answers == ref["accept"]
    return answers


def audit_cuts(z, calls, elig, old, metrics):
    for mode, cuts in z["cuts"].items():
        assert set(cuts) == {"all", "stable", "2014", "2021", "2023", "2014+2021"}
        for cut, result in cuts.items():
            single = {(t, k) for t, k in elig if calls[t][mode][cut]}
            for key, selected in (
                ("transfer", single),
                ("shared", single & old),
                ("added", single - old),
                ("union", old | single),
            ):
                assert result[key] == {
                    "n": len(selected),
                    "net": sum(metrics[p][0] for p in selected),
                    "mae_change_pp": pytest.approx(
                        sum(metrics[p][1] for p in selected) / 2496, abs=1e-10
                    ),
                }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_separate_clock_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    key = "city-resale-votetwin-20261215-v1.json"
    votes = load(key, doc["inputs"][key])["publication_proxy"]
    panel, dates, prices = context(doc)
    pool = []
    inputs = {}
    for s, g in panel.items():
        labels = outcomes(s, g, prices, dates)
        raw, _ = rebuild(g, votes[s], prices, labels, False)
        pool.extend(sample(g, raw, s, labels, doc["publication_proxy"][s]))
        inputs[s] = labels, raw
    for s, g in panel.items():
        labels, raw = inputs[s]
        z = doc["publication_proxy"][s]
        prior, _ = decisions(g, dates, prices, 2)
        alarms = recreate(g, dates, prices, prior, "B")
        old = set()
        elig = set()
        metrics = {}
        calls = {}
        moves = {}
        for w in g["windows"]:
            t = w["origin"]
            for k, c in w["cities"].items():
                prev = "P" in alarms.get(t, {}).get(k, {}).get("actions", "")
                simple = k in g["groups"]["market16"]
                target = simple and "B" in raw.get(t, {}).get(k, {}).get("actions", "")
                if not (prev or target):
                    continue
                if simple:
                    y = labels[t, k]
                    f = c["forecast_pct"]["A"]
                    metrics[t, k] = (
                        int(f * y < 0) - int(f * y > 0),
                        abs(y + f / 2) - abs(y - f),
                    )
                    if prev:
                        old.add((t, k))
                flags = "PBCD" if prev else ""
                if target:
                    elig.add((t, k))
                    if t not in calls:
                        calls[t] = {
                            mode: gates(
                                w,
                                dates,
                                [r for r in pool if mode == "both" or r[2] == s],
                                z["training"][t][mode],
                            )
                            for mode in ("same", "both")
                        }
                    q = calls[t]
                    if not prev:
                        flags = (
                            ("P" if q["both"]["stable"] else "")
                            + ("B" if q["both"]["all"] else "")
                            + ("C" if q["same"]["all"] else "")
                        )
                moves.setdefault(t, {})[k] = {"actions": flags, "target": target}
        assert z["training"].keys() == calls.keys()
        assert z["rows"] == moves
        audit_cuts(z, calls, elig, old, metrics)
        verify_stats(z, g, labels, moves)
        verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
