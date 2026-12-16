"""Replicate conflict-only forecasts on the original and simplified panels."""

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_bandduel import CONTROLS, evaluate, replay, subset
from .run_city_resale_bandchoice import study

PARENT = "city-resale-bandchoice-20261214-v2.json"
PARENT_SHA = "e55ead96507865a5608d36d5ba6cc7119afe3f6b22d628213ec56b73613dcf69"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDDUEL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5d47120f0a19379fd6ef19485ec49a6cfeaecf808a4cbcf5ca86891f9f883c69"


def build():
    index = {}

    def compute(rows, name, proxy):
        if name in ("primary", "external"):
            return evaluate(subset(rows, index))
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
        batch = replay(rows, ids, train)
        if name == "joint":
            index.update({w["origin"]: w["cities"] for w in batch})
        return evaluate(batch)

    doc = study(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        "city_resale_bandduel",
        compute,
        "P",
        CONTROLS,
    )
    data = doc["publication_proxy"]["revision"]
    for k, z in data["results"].items():
        audit = z["all"]["audit"]
        data["checks"][k + "_stress"] = min(audit["drop12"], audit["outside"]) > 0
    doc["passed"] = all(data["checks"].values())
    return doc


if __name__ == "__main__":
    run(build)
