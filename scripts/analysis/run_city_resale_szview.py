"""Replay the unchanged Beijing rule in a second city, without pooling the gate."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_szview import (
    CITY,
    DIGEST,
    SOURCE,
    city_panel,
    evaluate,
    passes,
    reports,
)
from .city_resale_visitage import orders, replay, sources
from .run_city_regime import _verified
from .run_city_resale_bargain import PARENT as CLOCK
from .run_city_resale_bargain import baselines
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_visitage import check

PARENT = "city-resale-visitage-20261215-v1.json"
PARENT_SHA = "53c0c574e464377a7c28fbb57e56f6ff6f1042e534026ecf1dad875c4fb9c66e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SZVIEW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "281b72adc2ad3915c40860fe0d07530b159e8ade069c1ff6f7c8f657b23f7ae8"


def compare(stats, prior):
    if [r for r in stats["ledger"] if r["city"] != CITY] != prior["ledger"]:
        raise ValueError("changed non-Shenzhen viewing report")
    for tag in ("all", "recent"):
        z = stats[tag]
        ref = prior[tag]
        if any(z["scores"][a] != ref["scores"][a] for a in "FNJK"):
            raise ValueError("changed underlying forecasts")
        if any(p != ref["by_city"][k] for k, p in z["by_city"].items() if k != CITY):
            raise ValueError("changed other city")


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SOURCE: DIGEST})
    old, new = sources()
    extra, acquired = reports()
    prior = json.loads(_verified(OUTPUT_ROOT / CLOCK, doc["inputs"][CLOCK]))
    base = {**doc, "publication_proxy": prior["publication_proxy"]}
    calendars = {
        s: orders(proxy["primary"][s]["windows"], old, new + extra)
        for s in ("initial", "revision")
    }
    results = {}
    for s, key, rows, restored, _ in baselines(base, proxy, markets, books):
        if (
            rows[-1]["issued_on"]
            >= min(doc["news_available_at"], *(r["acquired"] for r in extra))[:10]
        ):
            raise ValueError("review retrieval overlap")
        seq, ledger = replay(rows, restored, calendars[s])
        stats = evaluate(seq, ledger)
        compare(stats, doc["publication_proxy"][s]["results"][key])
        group = results.setdefault(s, {"results": {}, "checks": {}})
        group["results"][key] = stats
        if key in ("primary", "joint"):
            group["checks"][key] = check(stats)
        if key == "joint":
            isolated = city_panel(seq, ledger)
            if isolated["all"]["pairs"] != stats["all"]["by_city"][CITY]:
                raise ValueError("inconsistent Shenzhen subpanel")
            group["shenzhen"] = isolated
            group["checks"]["shenzhen"] = passes(isolated)
    if len(results) != 2 or any(
        len(g["results"]) != 5 or len(g["checks"]) != 3 for g in results.values()
    ):
        raise ValueError("incomplete comparison")
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_szview")
    out.update(
        news_available_at=acquired,
        independent_city_verified=all(
            g["checks"]["shenzhen"] for g in results.values()
        ),
    )
    return out


if __name__ == "__main__":
    run(build)
