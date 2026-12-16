"""Fit only on twenty other cities, then score the disjoint four, twelve and sixteen."""

import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_fold_harness import RESALE, run
from .city_resale_twinquarter import evaluate, replay, train
from .run_city_regime import _verified
from .run_city_resale_rebase import REPAIR
from .run_city_resale_turn import PARENT, PARENT_SHA

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINQUARTER_PROTOCOL_20261214.md"
PROTOCOL_SHA = "35bacf4af85045a3fafc53c0893eb94e16d177a3620cc483a40588fbbb8d2a47"
GROUPS = ("wide", "primary", "external", "replication", "fresh")


def stage(groups, s, rows, reference):
    panel = {k: groups[k][s]["windows"] for k in GROUPS}
    clock = panel["wide"]
    keys = [list(panel[k][0]["cities"]) for k in GROUPS]
    names = [city for group in keys for city in group]
    if (
        list(map(len, keys)) != [20, 4, 12, 8, 8]
        or len(set(names)) != 52
        or set(names).intersection(HOLDOUT_CITIES)
        or len(clock) != 156
    ):
        raise ValueError("unmatched or overlapping cities")
    lag = 2 if s == "initial" else 1
    fields = ("origin", "reference_month", "issued_on", "target_month")
    for group, group_keys in zip(GROUPS, keys, strict=True):
        if any(list(w["cities"]) != group_keys for w in panel[group]):
            raise ValueError("city change")
        for i, (w, c) in enumerate(zip(panel[group][-156:], clock, strict=True)):
            if (
                any(w[k] != c[k] for k in fields)
                or w["origin"] != rows[i + 4]["observation_month"] + "-12"
                or w["reference_month"] != rows[i + 4 - lag]["observation_month"]
                or w["target_month"] != rows[i + 10]["observation_month"]
                or w["issued_on"]
                != (w["origin"] if lag == 2 else rows[i + 3]["public_by_day"])
            ):
                raise ValueError("forecast clock mismatch")
    ticks = np.array([[r["ticks"][k][0] for k in names] for r in rows])
    public = [r["public_by_day"] for r in rows]
    predictions = train(ticks, public, clock, 20, lag)
    actual = {w["origin"]: ticks[i + 5 : i + 11, 20:] for i, w in enumerate(clock)}
    panel["sixteen"] = [
        {"origin": a["origin"], "cities": a["cities"] | b["cities"]}
        for a, b in zip(panel["replication"], panel["fresh"], strict=True)
    ]
    result = {}
    for group in (*GROUPS[1:], "sixteen"):
        g = evaluate(*replay(panel[group], predictions, names[20:], actual))
        if group != "sixteen":
            for period in ("all", "recent"):
                if g[period]["scores"]["N"] != reference[group][period]["rebuilt"]:
                    raise ValueError("unmatched N")
        result[group] = g
    return {
        "train": names[:20],
        "test": names[20:],
        "forecasts": predictions,
        "results": result,
    }


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    files = {**doc["sources"], **doc["code_sha256"]}
    for f, h in files.items():
        _verified(ROOT / f, h)
    files[PROTOCOL] = PROTOCOL_SHA
    for module in (
        "run_city_resale_twinquarter",
        "city_resale_twinquarter",
        "city_fold_harness",
        "run_city_resale_turn",
    ):
        path = f"scripts/analysis/{module}.py"
        files[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    data = {}
    for f, h in doc["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (RESALE.name, REPAIR):
            data[f] = json.loads(raw)
    rows = data[RESALE.name]["sources"]
    if len(rows) != 166 or any(
        r["observation_month"] != str(add_months(date(2013, 1, 1), i))[:7]
        for i, r in enumerate(rows)
    ):
        raise ValueError("broken calendar")
    changes = data[REPAIR]["tables"]["III"]["changes"]
    for k, values in rows[32]["ticks"].items():
        if values[:2] != changes[k]["old"]:
            raise ValueError("unmatched September edition")
        values[:2] = changes[k]["cn"]
    if any(v["windows"] for group in doc["retrieval"].values() for v in group.values()):
        raise ValueError("retrieval replay needed")
    scores = {
        s: stage(doc["publication_proxy"], s, rows, doc["audit"][s])
        for s in ("initial", "revision")
    }
    return {
        "kind": "city_resale_twinquarter_v1",
        "inputs": {**doc["inputs"], PARENT: PARENT_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": doc["retrieval"],
        "publication_proxy": scores,
        "passed": all(
            all(v["results"][k]["checks"].values())
            for v in scores.values()
            for k in ("primary", "external", "sixteen")
        ),
    }


if __name__ == "__main__":
    run(build)
