"""Assess training-city sensitivity of the direct six-month correction."""

import json
from collections import Counter
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_anchorpool as model
from .city_direction_metrics import hit
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .run_city_regime import _verified
from .run_city_resale_twinanchor import inputs, matrix, panels

DIRECT = "city-resale-anchordirect-20261214-v1.json"
DIRECT_SHA = "804b3e9249e68775b0ba5b1fca4fcdefe7dad7f1e7fbe8b6766e1b52f4f5487f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ANCHORPOOL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5d56676ee2d8651aa87eb565f293fb3a961c8d5bf4724bd61dd1682cbb3c4fe3"
ARMS = "BDLAFP"
PAIRS = tuple(k + "-N" for k in ARMS) + tuple("B-" + k for k in ARMS[1:]) + ("L-F",)


def evaluate(windows, archive, cities, reference):
    rows = []
    events = []
    spaced = Counter(n=0, net=0)
    last = {}
    index = {k: i for i, k in enumerate(cities)}
    for i, w in enumerate(windows):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            f = model.decide(n, archive.get(t), index[k])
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
            if "B" in flips and i - last.get(k, -6) >= 6:
                last[k] = i
                spaced.update(n=1, net=gain)
        rows.append({"origin": t, "cities": cells})
    out = {"events": events, "spaced": spaced}
    checks = {"spaced": spaced["net"] > 0}
    for key, seq in (("all", rows), ("recent", rows[-70:])):
        g = out[key] = summarize(seq, PAIRS)
        if any(g["scores"][arm] != reference[key]["scores"][arm] for arm in "ND"):
            raise ValueError("unmatched parent scores")
        diff = g["pairs"]["B-N"]
        checks[key] = (
            diff["net"] > 0
            and diff["mae_delta_pp"] <= 0
            and g["scores"]["N"]["coverage"] == g["scores"]["B"]["coverage"]
        )
    g = out["all"]
    checks["year"] = min(v["B-N"] for v in g["omit_year"].values()) > 0
    checks["controls"] = all(g["pairs"]["B-" + k]["net"] > 0 for k in ARMS[1:])
    checks["intervals"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {**out, "checks": checks}


def first(events):
    result = {}
    for arm in ARMS:
        book = {}
        for e in sorted(events, key=lambda e: e["issued"]):
            if arm in e["flips"]:
                book.setdefault((e["city"], e["month"]), e["gain"])
        result[arm] = {"n": len(book), "net": sum(book.values())}
    return result


def sources():
    parent = json.loads(_verified(OUTPUT_ROOT / DIRECT, DIRECT_SHA))
    old, groups, rows = inputs()
    for f, h in parent["files"].items():
        if old["files"].get(f) != h:
            _verified(ROOT / f, h)
    for f, h in parent["inputs"].items():
        if old["inputs"].get(f) != h:
            _verified(OUTPUT_ROOT / f, h)
    return parent, groups, rows


def cohort(groups, stage, ref, rows):
    panel = panels(groups, stage)
    ticks, public, signs = matrix(panel, ref, rows)
    for w, clock in zip(panel["sixteen"], panel["wide"], strict=True):
        if w["origin"] != clock["origin"]:
            raise ValueError("unmatched combined panel")
        for key in ("issued_on", "reference_month"):
            w[key] = clock[key]
    return panel, ticks, public, signs


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent, groups, rows = sources()
    files = {**parent["files"], PROTOCOL: PROTOCOL_SHA}
    for module in ("run_city_resale_anchorpool", "city_resale_anchorpool"):
        f = f"scripts/analysis/{module}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    results = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        ref = parent["publication_proxy"][stage]
        panel, ticks, public, signs = cohort(groups, stage, ref, rows)
        archive = model.predict(
            ticks, public, panel["wide"], signs, lag, ref["forecasts"]
        )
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
        "kind": "city_resale_anchorpool_v1",
        "inputs": {**parent["inputs"], DIRECT: DIRECT_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": parent["retrieval"],
        "publication_proxy": results,
        "subset_count": model.TOTAL,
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
