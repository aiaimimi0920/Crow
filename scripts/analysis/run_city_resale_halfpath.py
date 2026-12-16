"""Reproduce the two-quarter model and separate path diagnosis from its training."""

import json
from collections import Counter, defaultdict
from datetime import date

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import hit
from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_halfpath import ARMS, labels, models, replay
from .city_resale_modelclash import stress
from .city_resale_stressmem import first_action
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-stressmem-20261214-v1.json"
PARENT_SHA = "93cddb5b27edcc4f510f5c3f0bfcf171aade7611d167e330ccbab80a1d34c111"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HALFPATH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ad22e0f4447f49babc9705e203168a8bd76439bce7463daf21ca8b9bb4af6da5"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N", "S-L", "S-H")


def primary_truth(cal, sources):
    # Only the four-city scoring history predates the common price panel.
    result = cal.copy()
    for r in sources:
        m = date.fromisoformat(r["observation_month"] + "-01")
        if m >= min(cal):
            continue
        ticks = {k: [round(10 * v)] for k, v in r["city_indices"].items()}
        if m in result or any(
            ticks[k][0] / 10 != v for k, v in r["city_indices"].items()
        ):
            raise ValueError("invalid early price table")
        result[m] = {"ticks": ticks, "public_by_day": r["public_by_day"]}
    return result


def audit(rows, cal):
    tape = []
    loss = []
    counts = defaultdict(Counter)
    for w in rows:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k, c in w["cities"].items():
            a, b, y = labels(cal, t, k, 6)
            if y != c["observed_sign"]:
                raise ValueError("inconsistent path truth")
            flags = c["forecast_sign"]
            s = flags["K"]
            path = ("F" if a * s < 0 else "") + ("B" if b * s < 0 else "")
            block = counts[path or "other"]
            block.update(n=1, miss=int(not hit(c, "K")))
            if c["est"] is None:
                continue
            truth = np.array([a, a, b, y])
            loss.append(np.r_[np.square(c["est"] - truth), truth**2])
            picks = "".join(j for j in ARMS if flags[j] != s)
            block.update(warm=1, warm_miss=int(not hit(c, "K")))
            if "S" in picks:
                block.update(gained=int(hit(c, "S")), lost=int(hit(c, "K")))
            if picks:
                tape.append(
                    [w["issued_on"], w["reference_month"], k, picks, [a, b], s, y]
                )
    return {
        "ledger": tape,
        "by_path": counts,
        "scored": len(loss),
        "mse_and_zero": np.mean(loss, axis=0).tolist() if loss else None,
        "S-K": stress(rows, "S", "K"),
    }


def evaluate(rows, cal, parent, key):
    out = {}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][a] != parent[tag]["scores"][a] for a in "KN"):
            raise ValueError("different baseline scores")
        a = z["audit"] = audit(batch, cal)
        if (
            sum(v["miss"] for v in a["by_path"].values())
            != z["n"] - z["scores"]["K"]["hits"]
        ):
            raise ValueError("miscounted misses")
        gates[tag] = all(
            z["pairs"][p]["net"] > 0 and z["pairs"][p]["mae_delta_pp"] <= 0
            for p in ("S-N", "S-K")
        )
        out[tag] = z
    z = out["all"]
    s = z["audit"]["S-K"]
    gates["stress"] = min(s["drop_two"], s["drop_city"], s["spaced"], *s["phases"]) > 0
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
    )
    if key == "joint":
        gates["controls"] = min(z["pairs"][p]["net"] for p in ("S-L", "S-H")) > 0
    return {**out, "gates": gates}


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    early = "city-direction-20261212-v1.json"
    sources = json.loads(_verified(OUTPUT_ROOT / early, doc["inputs"][early]))[
        "sources"
    ]
    primary_cal = primary_truth(books[0], sources)
    results = {}
    main = {}
    for s, k, rows, cal, _ in panels(doc, proxy, markets, books):
        if k == "joint":
            ids = {
                city: g
                for g, q in proxy.items()
                for city in q[s]["windows"][-1]["cities"]
            }
            fitted = models(rows, cal, ids)
            results[s] = {"fits": fitted, "results": {}, "checks": {}}
        group = results[s]
        names = dict.fromkeys(rows[0]["cities"], "extra") if k == "market16" else ids
        subset = main[s] if k in ("primary", "external") else None
        seq = replay(rows, cal, names, group["fits"], subset)
        if k == "joint":
            main[s] = {w["origin"]: w for w in seq}
        z = evaluate(
            seq,
            primary_cal if k == "primary" else cal,
            doc["publication_proxy"][s]["results"][k],
            k,
        )
        group["results"][k] = z
        if k != "market52":
            group["checks"][k] = all(z["gates"].values())
    res = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_halfpath"
    )
    res["first_action"] = {
        k: first_action(
            g["results"][k]["all"]["audit"]["ledger"] for g in results.values()
        )
        for k in ("joint", "primary", "external", "market52", "market16")
    }
    return res


if __name__ == "__main__":
    run(build)
