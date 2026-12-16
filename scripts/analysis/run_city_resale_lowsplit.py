"""Audit expected alert yield using only the verified, previously scored ledgers."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import run
from .city_resale_lowsplit import book, measure, passes
from .run_city_regime import _verified
from .run_city_resale_lowpivot import PARENT as ECHO
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-lowblend-20261215-v1.json"
PARENT_SHA = "8b4316855141b5e200277908a49995a008adb5f13a897ec278c7fb69f273a806"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOWSPLIT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "5abeb9eda1e3b7ba1e806ee717e0ebe60f240a7af19c9d094ef0e1eb2cefbe30"


def panel(prior, groups, full):
    rows = prior["ledger"]
    eligible = {(v["origin"], v["city"]) for v in rows}
    for v in rows:
        source = groups[v["origin"]][0][v["city"]]
        if any(source[k] != x for k, x in v.items()):
            raise ValueError("subset mismatch")
    size = len(prior["all"]["by_city"])
    count = prior["all"]["n"] // size
    first = date.fromisoformat(prior["all"]["first"])
    days = [str(add_months(first, i)) for i in range(count)]
    if (
        days[-1] != prior["all"]["last"]
        or days[-70] != prior["recent"]["first"]
        or any(t not in days for t, k in eligible)
    ):
        raise ValueError("calendar mismatch")
    result = {}
    for tag, num in (("all", count), ("recent", 70), ("last32", 32)):
        z = measure(days[-num:], groups, eligible, size * num, full)
        if full:
            old = prior["alerts"][tag]["3"]
            for a in "SWCU":
                if z[a]["slots"] != old["slots"] or any(
                    z[a][k] != v for k, v in old[a].items()
                ):
                    raise ValueError("different budget controls")
        result[tag] = z
    return result


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    old = json.loads(_verified(OUTPUT_ROOT / ECHO, doc["inputs"][ECHO]))[
        "publication_proxy"
    ]
    results = {}
    for s, g in doc["publication_proxy"].items():
        refs = g["results"]
        pools = {
            k: book(refs[k]["ledger"], old[s]["results"][k]["ledger"])
            for k in ("joint", "market52", "market16")
        }
        stats = {
            k: panel(v, pools.get(k, pools["joint"]), k in pools)
            for k, v in refs.items()
        }
        results[s] = {
            "results": stats,
            "checks": {k: passes(stats[k]) for k in ("joint", "market16")},
        }
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lowsplit"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        alert_passed=out["passed"],
        passed=False,
    )
    return out


if __name__ == "__main__":
    run(build)
