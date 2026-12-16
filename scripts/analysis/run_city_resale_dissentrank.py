"""Separate sustained leaders from unsupported contrarian forecasts."""

from . import city_resale_dissentrank as model
from .city_fold_harness import run
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_tailout import study

PARENT = "city-resale-dissentage-20261216-v1.json"
PARENT_SHA = "0b7cffac27e0a4e76687c1e6a3d1f1e97c5a7d98157d5514545e5204da0a8983"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DISSENTRANK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "350daf3913cb1734a32fbb53e0b9ad87aba13f05a68f18db02f8629fff591770"


def build():
    final = study(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, model)
    groups = []
    for g in final["publication_proxy"].values():
        groups.extend(g["audit"][k]["ledger"] for k in model.POOLS)
        g["checks"]["outside_discovery"] = all(
            g["audit"][k]["clean"][label] > 0
            for k in REQUIRED
            for label in ("without_beijing", "without_discovery_years", "outside_early")
        )
        g["checks"]["both_sides"] = all(
            g["audit"][k]["clean"][a]["net"] >= 0 for k in REQUIRED for a in "BC"
        )
    final["post_hoc_ceiling"] = model.ceiling(groups)
    final["passed"] = all(
        all(g["checks"].values()) for g in final["publication_proxy"].values()
    )
    return final


if __name__ == "__main__":
    run(build)
