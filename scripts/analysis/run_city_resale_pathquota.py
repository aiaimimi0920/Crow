"""Paired swaps and synchronized calendar uncertainty, not city-level resampling."""

from collections import Counter
from itertools import accumulate
from statistics import mean

import numpy as np

from . import city_resale_originclock as scoring
from . import city_resale_pathquota as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathrank import NAMES, compare, forecast
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathrank-20261216-v1.json"
PARENT_SHA = "2a187047135e0e7e5d5ec2eb246844c97059b2d4f39ff85b3574d54ddc611025"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHQUOTA_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e933b96d81803021d0c66bdda1563f88bb1cf762c7d2c12005f4e52dcce6a45c"


def interval(months):
    n = len(months)
    starts = np.random.default_rng(20261216).integers(n, size=(4000, (n + 11) // 12))
    idx = (starts[:, :, None] + np.arange(12)).reshape(4000, -1)[:, :n] % n
    den = np.array([len(row) for row in months])[idx].sum(axis=1)
    if not den.all():
        raise ValueError("empty bootstrap replicate")
    simulated = np.array([sum(row) for row in months])[idx].sum(axis=1) / den
    return np.quantile(simulated, [0.025, 0.975]).tolist()


def block(scores, gain, stats):
    n = len(scores)
    if n == 0:
        return None
    for a, b in ("PB", "CD"):
        if sorted(v[a] for v in scores.values()) != sorted(
            v[b] for v in scores.values()
        ):
            raise ValueError("changed alarm budget")
        for name, cut in (("flip", lambda x: x > 0.5), ("alert", lambda x: 3 * x >= 1)):
            left, right = ({k for k, v in scores.items() if cut(v[j])} for j in (a, b))
            key = a + b + "_" + name
            stats[key + "_n"] += len(left)
            stats[key + "_swaps"] += len(left - right)
            if name == "alert":
                stats[key + "_fp_delta"] += sum(gain[k] != 1 for k in left) - sum(
                    gain[k] != 1 for k in right
                )
            else:
                stats[key + "_net_delta"] += sum(gain[k] for k in left) - sum(
                    gain[k] for k in right
                )
    hits = {}
    for name in "BC":
        ids = model.order(scores, name)
        stats[name + "_ceiling"] += max(accumulate((gain[k] for k in ids), initial=0))
        hits[name] = list(accumulate(int(gain[k] == 1) for k in ids))
    if n == 1:
        stats["single"] += 1
        return None
    diff = [a - b for a, b in zip(hits["C"][:-1], hits["B"][:-1], strict=True)]
    stats["blocks"] += 1
    stats["win" if sum(diff) > 0 else "loss" if sum(diff) < 0 else "tie"] += 1
    stats["all_equal"] += int(not any(diff))
    return mean(diff)


def audit(tape, plans):
    ledger = {}
    samples = []
    for name, (ids, _) in plans.items():
        stats = Counter()
        months = []
        for w in tape:
            if not any(c["estimate"] for c in w["cities"].values()):
                continue
            cells = w["cities"]
            values = []
            for h in (-1, 1):
                group = {
                    k: cells[k]["estimate"]["scores"]
                    for k in ids
                    if cells[k]["estimate"] and cells[k]["forecast_sign"]["A"] == h
                }
                v = block(
                    group, {k: -h * cells[k]["observed_sign"] for k in group}, stats
                )
                if v is not None:
                    values.append(v)
            months.append(values)
        samples.append(months)
        ledger[name] = {
            "stats": dict(stats),
            "mean": mean(x for r in months for x in r),
            "interval": interval(months),
            "months": months,
        }
    combined = [
        [v for row in batch for v in row] for batch in zip(*samples, strict=True)
    ]
    return {
        "by_fold": ledger,
        "mean": mean(x for r in combined for x in r),
        "interval": interval(combined),
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        plans = model.folds(g["groups"])
        tape = model.replay(
            panel, stage, cal, doc["publication_proxy"][stage]["forecasts"], plans
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = list(map(forecast, tape))
        z["quota"] = audit(tape, plans)
        z["recent_quota"] = audit(tape[-70:], plans)
        for k in (*REQUIRED, "external"):
            item = z["audit"][k]
            item["comparison"] = compare(tape[19:], g["groups"][k])
            item["recent_comparison"] = compare(tape[-70:], g["groups"][k])
            if k in REQUIRED:
                for p in (item["P"], item["strict"]["P"]):
                    z["checks"][k] &= (
                        min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                        and p["delta"] <= 0
                    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathquota"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, score_order=NAMES)
    return out


if __name__ == "__main__":
    run(build)
