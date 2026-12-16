"""Reconcile selection differences across two models of the same cities."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_peakphase import compare, evaluate, replay, subset
from .run_city_local_cashflow import SOURCE, SZ
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peakwidth-20261214-v1.json"
PARENT_SHA = "0805bb25612fdb3f599773e776b1ea587df3080b3b021a1a4016c1c1b42a314a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEAKPHASE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "cc13911638c7b816b88c404bf2cd0f20aca6ca7078e3310cef050131b4a66321"


def loan_book(doc):
    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))["sources"]

    data = {"北京": read(SOURCE.name)["北京"], "深圳": read(SZ.name)}
    loans = {k: {r["observation_month"]: r for r in rows} for k, rows in data.items()}
    if any(len(loans[k]) != len(v) for k, v in data.items()):
        raise ValueError("duplicate household loan observation")
    return loans


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    pair, bands = calendars(doc, books), sizes(doc, books)
    actual = history(doc)[0]
    loans = loan_book(doc)
    results = {}
    main = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        small = key == "market16"
        group = results.setdefault(s, {"results": {}, "checks": {}})
        if key in ("primary", "external"):
            seq = subset(rows, main[s])
        else:
            seq = replay(rows, pair[small], bands[small], actual, loans)
        if key == "joint":
            main[s] = {w["origin"]: w for w in seq}
            group["evidence"] = {w["origin"]: w["local"] for w in seq if w["local"]}
        z = evaluate(seq, doc["publication_proxy"][s]["results"][key])
        group["results"][key] = z
        group["checks"][key] = all(z["gates"].values())
        if key == "market52":
            group["disagreement"] = compare(
                group["results"]["joint"]["all"]["audit"]["ledger"],
                z["all"]["audit"]["ledger"],
            )
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peakphase"
    )


if __name__ == "__main__":
    run(build)
