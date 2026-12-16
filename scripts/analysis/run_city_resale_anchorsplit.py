"""Paired evaluation of market and city contributions to six-month turns."""

import json
from collections import Counter
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_direction_metrics import hit
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .city_resale_anchorsplit import ARMS, decide, predict
from .run_city_regime import _verified
from .run_city_resale_anchorpool import cohort, sources

POOL = "city-resale-anchorpool-20261214-v1.json"
POOL_SHA = "4084316ab2a6bf48ac0c8aafd7746adacd26833b192d84cd031112a182930381"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ANCHORSPLIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "cfe98f2c25b9ecc8293256f1a5de5b5bf39f272aab51b8dd55c675e4deb0f431"
PAIRS = tuple(k + "-N" for k in ARMS) + tuple("S-" + k for k in ARMS[1:])


def attribution(events):
    result = {
        k: Counter(n=0, net=0)
        for k in ("S_only", "D_only", "shared", "market", "local", "both")
    }
    for e in events:
        arms = e["flips"]
        if "S" in arms:
            result["shared" if "D" in arms else "S_only"].update(n=1, net=e["gain"])
            part = "both" if "J" in arms else "market" if "M" in arms else "local"
            result[part].update(n=1, net=e["gain"])
        elif "D" in arms:
            result["D_only"].update(n=1, net=e["gain"])
    return result


def evaluate(windows, archive, cities, reference):
    rows, events = [], []
    spaced = Counter(n=0, net=0)
    last = {}
    ids = {k: j for j, k in enumerate(cities)}
    for i, w in enumerate(windows):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            f = decide(n, archive.get(t), ids[k])
            cell = cells[k] = project(c, f)
            flips = [a for a in ARMS if f[a] != n]
            if not flips:
                continue
            gain = int(hit(cell, flips[0])) - int(hit(cell, "N"))
            events.append(
                {
                    "origin": t,
                    "issued": w["issued_on"],
                    "month": w["reference_month"],
                    "city": k,
                    "gain": gain,
                    "flips": flips,
                    "N": n,
                    "y": c["observed_pct"],
                }
            )
            if "S" in flips and i - last.get(k, -6) >= 6:
                last[k] = i
                spaced.update(n=1, net=gain)
        rows.append({"origin": t, "cities": cells})
    out = {"events": events, "spaced": spaced, "attribution": attribution(events)}
    checks = {"spaced": spaced["net"] > 0}
    for key, seq in (("all", rows), ("recent", rows[-70:])):
        g = out[key] = summarize(seq, PAIRS)
        if any(g["scores"][arm] != reference[key]["scores"][arm] for arm in "ND"):
            raise ValueError("changed baseline")
        d = g["pairs"]["S-N"]
        checks[key] = (
            d["net"] > 0
            and d["mae_delta_pp"] <= 0
            and g["scores"]["N"]["coverage"] == g["scores"]["S"]["coverage"]
        )
    g = out["all"]
    checks["year"] = min(v["S-N"] for v in g["omit_year"].values()) > 0
    checks["controls"] = all(g["pairs"]["S-" + k]["net"] > 0 for k in ARMS[1:])
    checks["intervals"] = all(
        v["S-N"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {**out, "checks": checks}


def first(events):
    out = {}
    for arm in ARMS:
        book = {}
        for e in sorted(events, key=lambda e: e["issued"]):
            if arm in e["flips"]:
                book.setdefault((e["city"], e["month"]), e["gain"])
        out[arm] = {"n": len(book), "net": sum(book.values())}
    return out


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / POOL, POOL_SHA))
    old, groups, rows = sources()
    for f, h in parent["files"].items():
        if old["files"].get(f) != h:
            _verified(ROOT / f, h)
    for f, h in parent["inputs"].items():
        if old["inputs"].get(f) != h:
            _verified(OUTPUT_ROOT / f, h)
    files = {**parent["files"], PROTOCOL: PROTOCOL_SHA}
    for module in ("run_city_resale_anchorsplit", "city_resale_anchorsplit"):
        f = f"scripts/analysis/{module}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    results = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        ref = parent["publication_proxy"][stage]
        panel, ticks, public, signs = cohort(groups, stage, ref, rows)
        archive = predict(ticks, public, panel["wide"], signs, lag, ref["forecasts"])
        scores = {
            g: evaluate(panel[g], archive, ref["test"], base)
            for g, base in ref["results"].items()
        }
        results[stage] = {
            "results": scores,
            "forecasts": archive,
            "train": ref["train"],
            "test": ref["test"],
        }
    return {
        "kind": "city_resale_anchorsplit_v1",
        "inputs": {**parent["inputs"], POOL: POOL_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": parent["retrieval"],
        "publication_proxy": results,
        "first_by_quote": {
            g: first([e for r in results.values() for e in r["results"][g]["events"]])
            for g in results["initial"]["results"]
        },
        "passed": all(
            all(s["results"][g]["checks"].values())
            for s in results.values()
            for g in ("primary", "external", "sixteen")
        ),
    }


if __name__ == "__main__":
    run(build)
