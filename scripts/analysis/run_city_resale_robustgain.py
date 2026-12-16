"""Audit paired incremental contributions without selecting a winning specification."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_robustgain import STAGES, estimate, gates, merge
from .run_city_regime import _verified
from .run_city_resale_bargain import PARENT as CLOCK
from .run_city_resale_bargain import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-relativebid-20261215-v1.json"
PARENT_SHA = "166dbd9e68e0c51a6bae77cfd87f59da544308077a90a3c98988c23fda2f21eb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ROBUSTGAIN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "606260b1d78fe823e827b6a72ba227ad45af8ef232b20ec13adaeca2a06478c8"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    clock = json.loads(_verified(OUTPUT_ROOT / CLOCK, doc["inputs"][CLOCK]))[
        "publication_proxy"
    ]
    base = {**doc, "publication_proxy": clock}
    pending = {}
    results = {stage: {"results": {}, "checks": {}} for stage in STAGES}
    for stage, key, rows, restored, _ in baselines(base, proxy, markets, books):
        if rows[-1]["issued_on"] >= doc["news_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        seq = merge(rows, restored)
        if stage == "initial":
            pending[key] = seq
            continue
        first = pending.pop(key)
        both = {"initial": first, "revision": seq}
        full = estimate(both)
        recent = estimate({k: v[-70:] for k, v in both.items()})
        for s in STAGES:
            z = {"all": full[s], "recent": recent[s]}
            for tag, item in z.items():
                parent = doc["publication_proxy"][s]["results"][key][tag]["scores"]
                old = clock[s]["results"][key][tag]["scores"]
                if (
                    any(item["scores"][a] != parent[a] for a in "FKN")
                    or item["scores"]["L"] != old["L"]
                ):
                    raise ValueError("different prior scores")
            z["gates"] = gates(z)
            results[s]["results"][key] = z
            if key in ("primary", "joint"):
                results[s]["checks"][key] = all(z["gates"].values())
    if pending or any(
        set(g["checks"]) != {"primary", "joint"} for g in results.values()
    ):
        raise ValueError("unpaired clocks")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_robustgain"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
