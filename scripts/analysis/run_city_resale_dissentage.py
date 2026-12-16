"""Measure early corrections and late exits without pooling their release gates."""

from . import city_resale_dissentage as model
from .city_fold_harness import run
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_tailout import study

PARENT = "city-resale-dissentexit-20261216-v1.json"
PARENT_SHA = "cb2eeaf4dbe7934dbb411a304b0afec60b362bd0f4ad39a4346f1c6eb7e3e6ed"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DISSENTAGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d9eaac318bf19c8a299789850c0671480aa4a7627848b7801d371f4c9d6afb31"


def build():
    final = study(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, model)
    both = []
    for g in final["publication_proxy"].values():
        both.extend(g["audit"][k]["ledger"] for k in model.POOLS)
        g["checks"]["outside_discovery"] = all(
            g["audit"][k]["clean"][a]["event"]["outside"] > 0
            for k in REQUIRED
            for a in "PBC"
        )
    final["post_hoc_ceiling"] = model.ceiling(both)
    final["passed"] = all(
        all(g["checks"].values()) for g in final["publication_proxy"].values()
    )
    return final


if __name__ == "__main__":
    run(build)
