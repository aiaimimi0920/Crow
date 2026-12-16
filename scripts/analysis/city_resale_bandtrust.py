"""Paired contrasts and out-of-cohort probability of an anchored forecast being right."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

import numpy as np

from .city_direction import direction
from .city_paired_study import month_counts
from .city_resale_bandbreak import count, evidence
from .city_resale_identity import histories

ARMS = "BCDGMH"


def feature(a, record, votes, total):
    s = direction(a)
    if not s or not record:
        return None
    b = sum(abs(a) + 1e-12 >= x for x in (0.3, 1, 3))
    triple = count(record, s) == 3
    majority = 2 * (votes[s] - 1) > total - 1
    flags = {
        "B": triple,
        "C": True,
        "D": record[0][0] == s and record[0][1] > 0,
        "G": all(v == s for v, _ in record[1:]),
        "M": majority,
        "H": triple and majority,
    }
    return b, flags, count(record, -s) == 3


def update(history, cs, ids, train):
    bucket = defaultdict(list)
    for k, c in cs.items():
        if ids[k] not in train or c["feature"] is None:
            continue
        band, flags, _ = c["feature"]
        for key, yes in flags.items():
            if yes:
                bucket[band, key].append(c["hit"])
    for key, v in bucket.items():
        n, y = history.get(key, (0, 0))
        history[key] = n + 1, y + mean(v)


def predict(profile, history):
    if profile is None:
        return None
    band, flags, _ = profile
    n, y = history.get((band, "C"), (0, 0))
    if n < 36:
        return None
    p = (y + 1) / (n + 2)
    result = dict.fromkeys(ARMS, p)
    for k, v in flags.items():
        if v and k != "C":
            count, success = history.get((band, k), (0, 0))
            if count:
                result[k] = (success + 12 * p) / (count + 12)
    return result


def replay(ledger, clock, cal, bands, ids, allowed):
    history = {g: {} for g in set(ids.values())}
    rows = []
    cursor = 0
    schedule = [clock[t] for t, _ in ledger]
    for (t, cities), info, limit in zip(
        ledger, schedule, histories(schedule), strict=True
    ):
        while cursor < limit:
            for g, h in history.items():
                update(h, rows[cursor]["cities"], ids, allowed - {g})
            cursor += 1
        m = date.fromisoformat(info["reference_month"] + "-01")
        records = evidence(cal, bands, m, info["issued_on"], ids)
        votes = Counter(direction(a) for _, a in cities.values())
        if cities.keys() != ids.keys() or info["origin"] != t:
            raise ValueError("unmatched cohort or forecast calendar")
        cs = {}
        for k, (_, a) in cities.items():
            f = feature(a, records.get(k), votes, len(cities))
            pred = predict(f, history[ids[k]])
            truth = info["cities"][k]["observed_pct"]
            cs[k] = {
                "feature": f,
                "side": direction(a),
                "hit": int(direction(a) == direction(truth)),
                "error": abs(a - truth),
                "prob": pred,
            }
        rows.append({"origin": t, "cities": cs})
    return rows


def match(rows, kind):
    monthly = []
    for w in rows:
        groups = defaultdict(lambda: [[], []])
        for c in w["cities"].values():
            if c["feature"] is None:
                continue
            band, flags, oppose = c["feature"]
            if oppose or (kind in ("D", "G") and not flags[kind]):
                continue
            key = c["side"], None if kind == "plain" else band
            groups[key][int(flags["B"])].append(c)
        hits = mae = 0.0
        n = 0
        for other, exposed in groups.values():
            if not other or not exposed:
                continue
            n += len(exposed)
            hits += sum(c["hit"] for c in exposed) - len(exposed) * mean(
                c["hit"] for c in other
            )
            mae += sum(c["error"] for c in exposed) - len(exposed) * mean(
                c["error"] for c in other
            )
        if n:
            monthly.append([w["origin"], n, hits, mae])
    if not monthly:
        return {"n": 0, "months": 0, "monthly_hit_pp": None}
    n = sum(v[1] for v in monthly)
    rate = [v[2] / v[1] for v in monthly]
    years = sorted({v[0][:4] for v in monthly})
    drops = (
        [mean(v[2] / v[1] for v in monthly if v[0][:4] != y) for y in years]
        if len(years) > 1
        else []
    )
    return {
        "n": n,
        "months": len(monthly),
        "monthly_hit_pp": 100 * mean(rate),
        "monthly_mae_pp": mean(v[3] / v[1] for v in monthly),
        "hit_pp": 100 * sum(v[2] for v in monthly) / n,
        "mae_pp": sum(v[3] for v in monthly) / n,
        "omit_best_month_pp": 100 * (sum(rate) - max(rate)) / (len(rate) - 1)
        if len(rate) > 1
        else None,
        "omit_best_year_pp": 100 * min(drops) if drops else None,
        "monthly": monthly,
    }


def scoring(rows, reference):
    cells = [c for w in rows for c in w["cities"].values()]
    if (
        sum(c["hit"] for c in cells) != reference["hits"]
        or sum(bool(c["side"]) for c in cells) != reference["directional_n"]
        or abs(mean(c["error"] for c in cells) - reference["mae_pp"]) > 1e-10
    ):
        raise ValueError("unmatched A")
    ready = [c for c in cells if c["prob"]]
    signal = [c for c in cells if c["feature"] and c["feature"][1]["B"]]
    changed = [c for c in ready if c["prob"]["B"] != c["prob"]["C"]]

    def losses(cs):
        return (
            {
                k: mean(
                    ((c["prob"][k] if c["prob"] else 0.5) - c["hit"]) ** 2 for c in cs
                )
                for k in ARMS
            }
            if cs
            else {}
        )

    days = tuple(w["origin"] for w in rows)
    delta = np.array(
        [
            sum(
                (c["prob"]["B"] - c["hit"]) ** 2 - (c["prob"]["C"] - c["hit"]) ** 2
                for c in w["cities"].values()
                if c["prob"]
            )
            for w in rows
        ]
    )
    ci = {
        length: np.quantile(
            month_counts(days, length) @ delta / len(cells), [0.025, 0.975]
        ).tolist()
        for length in (12, 24)
    }
    total = losses(cells)
    if abs(total["B"] - total["C"] - sum(delta) / len(cells)) > 1e-12:
        raise ValueError("inconsistent scoring contrast")
    return {
        "n": len(cells),
        "a": reference,
        "n_ready": len(ready),
        "n_changed": len(changed),
        "signal": len(signal),
        "signal_hits": sum(c["hit"] for c in signal),
        "all_scores": total,
        "ready_scores": losses(ready),
        "changed_scores": losses(changed),
        "intervals": ci,
        "match": {k: match(rows, k) for k in ("plain", "size", "D", "G")},
    }


def passes(periods):
    for p in periods.values():
        loss = p["all_scores"]
        hit = p["match"]["size"]["monthly_hit_pp"]
        if hit is None or hit <= 0 or not all(loss["B"] < loss[k] for k in ARMS[1:]):
            return False
    return all(v[1] < 0 for v in periods["all"]["intervals"].values())
