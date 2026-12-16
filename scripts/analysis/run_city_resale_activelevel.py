"""Reproduce the two historical city thresholds against the latest fixed calls."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_activelevel import evaluate, replay, subset
from .run_city_contract_floor import PROTOCOL as FLOOR
from .run_city_contract_floor import PROTOCOL_SHA as FLOOR_SHA
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peakphase-20261214-v1.json"
PARENT_SHA = "0c7801df71d005a33c8d72e2938315a54e4dea2ac831529b64f79090932b59ee"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ACTIVELEVEL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0da69b97e00bf49dc4f2a19034924789fe6dfa86f76112d560c7272b7a302c6a"
MODULE = "scripts/analysis/run_city_contract_floor.py"
MODULE_SHA = "aecd5d12eaa4e81a3131049e2bf32d64a04f96d7b3135c4ead64177b894ba5c3"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    _verified(ROOT / MODULE, MODULE_SHA)
    _verified(FLOOR, FLOOR_SHA)
    doc["code_sha256"][MODULE] = MODULE_SHA
    doc["sources"][FLOOR.relative_to(ROOT).as_posix()] = FLOOR_SHA
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    actual = history(doc)[0]
    results = {}
    main = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        parent = doc["publication_proxy"][s]["results"][key]
        if key in ("primary", "external"):
            seq = subset(rows, main[s])
        else:
            seq = replay(rows, actual, parent["all"]["audit"]["ledger"])
        if key == "joint":
            main[s] = {w["origin"]: w for w in seq}
        z = evaluate(seq, parent, key)
        group = results.setdefault(s, {"results": {}, "checks": {}})
        group["results"][key] = z
        group["checks"][key] = all(z["gates"].values())
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_activelevel"
    )


if __name__ == "__main__":
    run(build)
