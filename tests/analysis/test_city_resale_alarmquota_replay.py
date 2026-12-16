"""Count smaller forecasts directly, without using the fitted order statistic."""

import pytest

from tests.analysis.test_city_resale_alarmcohort_replay import rebuild
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_latchseed_replay import LAST as PARENT
from tests.analysis.test_city_resale_latchseed_replay import SHA as PARENT_SHA

LAST = "city-resale-alarmquota-20261216-v1.json"
SHA = "cac3aa6fcd16b873ae3f4611503bb7faff6479ad0ecfc2c61adfbcb140426cc3"


def actions(old, new):
    return "".join(
        a
        for a, include in zip("PBCD", (old or new, old, old and new, new), strict=True)
        if include
    )


def predict(g, cohort, prices, mode):
    result = {}
    for w in g["windows"]:
        t = w["origin"]
        if t not in cohort:
            continue
        prices_at = prices[ix(w["reference_month"])]
        ref = cohort[t]
        active = {k for k, q in ref.items() if "P" in q["actions"]}
        for k, r in w["cities"].items():
            f = r["forecast_pct"]
            h = r["forecast_sign"]["A"]
            x = abs(f["A"])
            if h * f["L"] <= 0 or h * (prices_at[k] - 1000) < 0:
                continue
            if mode == "local":
                if k not in ref:
                    continue
                tag = next(
                    key
                    for key in ("primary", "other48", "market16")
                    if k in g["groups"][key]
                )
                batch = [
                    j
                    for j in g["groups"][tag]
                    if j in ref and h * w["cities"][j]["forecast_pct"]["A"] > 0
                ]
                z = [abs(w["cities"][j]["forecast_pct"]["A"]) for j in batch]
                quota = len(set(batch) & active)
                weight = max(0, min(1, (quota - sum(a < x for a in z)) / z.count(x)))
                result.setdefault(t, {})[k] = {
                    "actions": actions(k in active, "B" in ref[k]["actions"]),
                    "weight": weight,
                }
                continue
            pool = {}
            for j in g["groups"]["donors"]:
                other = w["cities"][j]["forecast_pct"]
                if (
                    j != k
                    and min(other["A"] * h, other["L"] * h) > 0
                    and h * (prices_at[j] - 1000) >= 0
                ):
                    pool[j] = abs(other["A"])
            n = len(active & set(pool))
            rank = sum(v <= x if mode == "strict" else v < x for v in pool.values())
            chosen = rank < n
            if chosen or k in active:
                threshold = next(
                    (
                        v
                        for v in pool.values()
                        if sum(y < v for y in pool.values())
                        < n
                        <= sum(y <= v for y in pool.values())
                    ),
                    None,
                )
                result.setdefault(t, {})[k] = {
                    "actions": actions(k in active, chosen),
                    "available": len(pool),
                    "count": n,
                    "threshold": threshold,
                }
    return result


def check_extras(g, z, labels, moves, mode):
    for tag, q in z["signal"].items():
        seq = g["windows"][0 if tag == "primary" else 19 :]
        selected = [
            (w["origin"], k, r)
            for w in seq
            for k, r in moves.get(w["origin"], {}).items()
            if k in g["groups"][tag]
        ]
        forecasts = {
            (w["origin"], k): v["forecast_pct"]["A"]
            for w in seq
            for k, v in w["cities"].items()
        }

        def gain(t, k, forecasts=forecasts):
            x = forecasts[t, k] * labels[t, k]
            return int(x < 0) - int(x > 0)

        if mode == "local":
            assert q["expected"] == pytest.approx(
                sum(gain(t, k) * r["weight"] for t, k, r in selected)
            )
        for key, code in (("old_only", "PB"), ("new_only", "PD"), ("shared", "PBCD")):
            pairs = [(t, k) for t, k, r in selected if r["actions"] == code]
            monthly = {ix(t): 0 for t, k in pairs}
            delta = 0
            for t, k in pairs:
                monthly[ix(t)] += gain(t, k)
                f, y = forecasts[t, k], labels[t, k]
                delta += abs(f / 2 + y) - abs(f - y)
            assert q[key]["n"] == len(pairs)
            assert q[key]["net"] == sum(monthly.values())
            assert q[key]["recent"] == sum(
                v for m, v in monthly.items() if m >= ix(seq[-70]["origin"])
            )
            assert q[key]["mae_change_pp"] == pytest.approx(
                delta / (len(seq) * len(g["groups"][tag]))
            )
            assert q[key]["drop_six"] == min(
                sum(v for m, v in monthly.items() if not a <= m < a + 6)
                for a in range(ix(seq[0]["origin"]) - 6, ix(seq[-1]["origin"]) + 1)
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_separate_ranks():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    key = "city-resale-votetwin-20261215-v1.json"
    votes = load(key, doc["inputs"][key])["publication_proxy"]
    panel, dates, prices = context(doc)
    first = {"union": {}, "added": {}}
    for s in ("revision", "initial"):
        g = panel[s]
        labels = outcomes(s, g, prices, dates)
        cohort = rebuild(panel, votes, s, dates, prices)
        z = doc["publication_proxy"][s]
        for mode, ref in (
            ("transfer", z),
            ("local", z["local"]),
            ("strict", z["strict"]),
        ):
            moves = predict(g, cohort, prices, mode)
            assert ref["rows"] == moves
            verify_stats(ref, g, labels, moves)
            check_extras(g, ref, labels, moves, mode)
            if mode == "transfer":
                verify_loss(ref, g, labels, moves)
                for w in g["windows"]:
                    t = w["origin"]
                    for k, r in moves.get(t, {}).items():
                        x = labels[t, k] * w["cities"][k]["forecast_pct"]["A"]
                        for tag, values in first.items():
                            if tag == "union" or "B" not in r["actions"]:
                                values.setdefault(
                                    (k, w["reference_month"]), int(x < 0) - int(x > 0)
                                )
    for group, q in doc["first_print"].items():
        for tag, values in first.items():
            seq = [v for (k, m), v in values.items() if k in g["groups"][group]]
            assert q[tag] == {"n": len(seq), "net": sum(seq)}
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
