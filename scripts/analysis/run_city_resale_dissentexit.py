"""Check first exits separately from continued bullish calls, on unchanged coverage."""

from . import city_resale_dissentexit as model
from .city_fold_harness import run
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_tailout import study

PARENT = "city-resale-tailout-20261216-v1.json"
PARENT_SHA = "0a8dce2b1cc4d2afbcc48ab935932118517875a7b30b11bfabf34ce27b649dc1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DISSENTEXIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "56cb2c6dc843e513401160dc6d403fb1e2b7faccebbc810fd1fbceca04f58c8b"


def build():
    final = study(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, model)
    for g in final["publication_proxy"].values():
        g["checks"]["outside_discovery"] = all(
            g["audit"][k]["clean"][label] > 0
            for k in REQUIRED
            for label in ("without_beijing", "without_discovery_years")
        )
    final["passed"] = all(
        all(g["checks"].values()) for g in final["publication_proxy"].values()
    )
    return final


if __name__ == "__main__":
    run(build)
