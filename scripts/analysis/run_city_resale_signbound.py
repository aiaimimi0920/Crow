"""Shared monthly rounding uncertainty for frozen, opposing forecasts only."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_signbound import audit, passes, summary
from .run_city_regime import _verified
from .run_city_resale_flatfill import PARENT as SHOCK
from .run_city_resale_flatfill import sources
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mortgagecost-20261215-v1.json"
PARENT_SHA = "e33752c809f606c919425b66ced9a671eba20f85e3460a625fa0082d05840779"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SIGNBOUND_PROTOCOL_20261215.md"
PROTOCOL_SHA = "94b9b4c0193daae9d1a9162da21eb8d31082931f4ca9b06d1dd35fb044e35dfb"


def build():
    doc, proxy, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    prior = json.loads(_verified(OUTPUT_ROOT / SHOCK, doc["inputs"][SHOCK]))
    results: dict[str, dict] = {}
    for s, panel in prior["publication_proxy"].items():
        clock = {w["origin"]: w for w in proxy["primary"][s]["windows"]}
        g = results[s] = {"results": {}, "checks": {}}
        for key, old in panel["results"].items():
            data = audit(old["ledger"], cal, clock)
            origins = list(clock)[-175 if key == "primary" else -156 :]
            z = {
                "all": summary(data, old["all"], origins),
                "recent": summary(data, old["recent"], origins[-70:]),
                "ledger": data,
            }
            g["results"][key] = z
            if key in ("primary", "joint", "external", "market16"):
                core = key in ("primary", "joint")
                g["checks"][key] = passes(z["all"], core) and (
                    not core or passes(z["recent"], core)
                )
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing stage or panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_signbound"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
