"""Replay a fixed sign-symmetry experiment using only prior training-city labels."""

import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_fold_harness import RESALE, run
from .city_resale_twinanchor import evaluate, predict
from .run_city_regime import _verified
from .run_city_resale_rebase import REPAIR
from .run_city_resale_turn import PARENT
from .run_city_resale_twinquarter import GROUPS

QUARTER = "city-resale-twinquarter-20261214-v2.json"
QUARTER_SHA = "dd0edb4c432e6df1c72b8001e419434ee8b1d8641f28bede2194103ce3bc9049"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINANCHOR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "76e1331b3932294b12c5377ef4b9d925f08ee9ad1776885713d1930d10fb34aa"


def inputs():
    old = json.loads(_verified(OUTPUT_ROOT / QUARTER, QUARTER_SHA))
    for f, h in old["files"].items():
        _verified(ROOT / f, h)
    docs = {}
    for f, h in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (PARENT, RESALE.name, REPAIR):
            docs[f] = json.loads(raw)
    if any(v["windows"] for group in old["retrieval"].values() for v in group.values()):
        raise ValueError("actual clock must be reviewed")
    rows = docs[RESALE.name]["sources"]
    changes = docs[REPAIR]["tables"]["III"]["changes"]
    if rows[32]["observation_month"] != "2015-09":
        raise ValueError("unmatched edition")
    for k, v in rows[32]["ticks"].items():
        if v[:2] != changes[k]["old"]:
            raise ValueError("unmatched quote")
        v[:2] = changes[k]["cn"]
    return old, docs[PARENT]["publication_proxy"], rows


def panels(groups, stage):
    panel = {g: groups[g][stage]["windows"] for g in GROUPS}
    panel["sixteen"] = [
        {"origin": a["origin"], "cities": a["cities"] | b["cities"]}
        for a, b in zip(panel["replication"], panel["fresh"], strict=True)
    ]
    return panel


def matrix(panel, ref, rows):
    names = ref["train"] + ref["test"]
    if (
        len(set(names)) != 52
        or len(ref["train"]) != 20
        or set(names).intersection(HOLDOUT_CITIES)
    ):
        raise ValueError("overlapping or forbidden cities")
    signs = []
    for batch in zip(*(panel[g][-156:] for g in GROUPS), strict=True):
        if len({(w["origin"], w["issued_on"]) for w in batch}) != 1:
            raise ValueError("asynchronous forecast clock")
        calls = {
            k: c["forecast_sign"]["N"] for w in batch for k, c in w["cities"].items()
        }
        if list(calls) != names or list(batch[0]["cities"]) != ref["train"]:
            raise ValueError("different training pool")
        signs.append(list(calls.values()))
    ticks = np.array([[r["ticks"][k][0] for k in names] for r in rows])
    return ticks, [r["public_by_day"] for r in rows], np.array(signs)


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    old, groups, rows = inputs()
    files = {**old["files"], PROTOCOL: PROTOCOL_SHA}
    for module in ("run_city_resale_twinanchor", "city_resale_twinanchor"):
        f = f"scripts/analysis/{module}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    results = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        ref = old["publication_proxy"][stage]
        panel = panels(groups, stage)
        ticks, public, signs = matrix(panel, ref, rows)
        archive = predict(
            ticks, public, panel["wide"], signs, 20, lag, ref["forecasts"]
        )
        scores = {}
        for g, base in ref["results"].items():
            stats = scores[g] = evaluate(panel[g], archive, ref["test"])
            for p in ("all", "recent"):
                if any(
                    stats[p]["scores"][k] != base[p]["scores"][a]
                    for k, a in (("N", "N"), ("R", "B"))
                ):
                    raise ValueError("unmatched comparison")
        results[stage] = {
            "results": scores,
            "forecasts": archive,
            "train": ref["train"],
            "test": ref["test"],
        }
    return {
        "kind": "city_resale_twinanchor_v1",
        "inputs": {**old["inputs"], QUARTER: QUARTER_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": old["retrieval"],
        "publication_proxy": results,
        "passed": all(
            all(s["results"][g]["checks"].values())
            for s in results.values()
            for g in ("primary", "external", "sixteen")
        ),
    }


if __name__ == "__main__":
    run(build)
