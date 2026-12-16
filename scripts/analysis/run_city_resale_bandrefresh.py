"""Test whether stale training snapshots explain repeated errors."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_bandrefresh import CONTROLS, evaluate, replay, subset
from .run_city_regime import _verified
from .run_city_resale_bandchoice import study

PARENT = "city-resale-bandduel-20261214-v1.json"
PARENT_SHA = "504dd73c4b1810998feabb01c6943aa2007b63472f6f44b6ea994b032f58e058"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDREFRESH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "8001ef4570eae97b5fd0755581221fa3472bed8f05a9c78dff43fc8cf29bdf92"


def build():
    index = {}
    prior = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))[
        "publication_proxy"
    ]["revision"]["results"]

    def compute(rows, name, proxy):
        if name in ("primary", "external"):
            return evaluate(subset(rows, index), prior[name])
        if name == "market16":
            ids = {
                k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group
            }
            train = set(ids.values())
        else:
            ids = {
                k: g
                for g, q in proxy.items()
                for k in q["revision"]["windows"][-1]["cities"]
            }
            train = TRAIN
        batch = replay(rows, prior[name]["all"]["audit"]["ledger"], ids, train)
        if name == "joint":
            index.update({w["origin"]: w["cities"] for w in batch})
        return evaluate(batch, prior[name])

    doc = study(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        "city_resale_bandrefresh",
        compute,
        "F",
        CONTROLS,
    )
    data = doc["publication_proxy"]["revision"]
    for k, z in data["results"].items():
        audit = z["all"]["audit"]
        data["checks"][k + "_stress"] = (
            min(audit["drop12"], audit["outside"], audit["snapshot_net"]) > 0
        )
    doc["passed"] = all(data["checks"].values())
    return doc


if __name__ == "__main__":
    run(build)
