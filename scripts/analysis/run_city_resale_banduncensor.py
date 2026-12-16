"""Run a matched inclusion sensitivity with both prior decision ledgers pinned."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_bandbridge import replay as bridge
from .city_resale_banduncensor import accepted, evaluate, replay, subset
from .city_resale_callpair import paired_calls
from .run_city_regime import _verified
from .run_city_resale_bandbridge import PARENT as REFRESH
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandbridge-20261214-v1.json"
PARENT_SHA = "b8d4417b201eec38b4dd74a705c0cbe6e1c40e24bf0cb1e5f1ce5f86d0a85b48"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDUNCENSOR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "4ec752798e0186d00fa00bcb316c3d89b651f4dfcf1cb8115ed352a482e67872"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    panels = paired_calls(doc, proxy, markets, books)

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]["revision"]

    refresh = read(REFRESH)["results"]
    wave = read(WAVE)
    controls = {**wave["results"], **wave["transfer"]}
    all_ids = {
        k: g for g, q in proxy.items() for k in q["revision"]["windows"][-1]["cities"]
    }
    small = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
    results = {}
    pools = {}
    index = {}
    for name in ("joint", "primary", "external", "market52", "market16"):
        rows = panels[name]
        for w, b in zip(rows, bridge(rows, refresh[name], controls[name]), strict=True):
            w["cities"] = b["cities"]
        if name in ("primary", "external"):
            batch = subset(rows, index)
        else:
            ids, allowed = (
                (small, set(small.values())) if name == "market16" else (all_ids, TRAIN)
            )
            batch, pools[name] = replay(
                rows, ids, allowed, refresh[name]["all"]["audit"]["ledger"]
            )
            if name == "joint":
                index = {w["origin"]: w["cities"] for w in batch}
        results[name] = evaluate(
            batch, doc["publication_proxy"]["revision"]["results"][name], refresh[name]
        )
    data = {
        "results": results,
        "pools": pools,
        "checks": {name: accepted(z) for name, z in results.items()},
    }
    return receipt(
        doc,
        {"revision": data},
        PARENT,
        PARENT_SHA,
        PROTOCOL_SHA,
        "city_resale_banduncensor",
    )


if __name__ == "__main__":
    run(build)
