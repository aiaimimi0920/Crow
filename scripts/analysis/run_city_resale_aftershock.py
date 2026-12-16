"""Cross-fit early shock probabilities on the corrected monthly panels."""

import json

from . import city_resale_aftershock as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_inventory_cover import SOURCE
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shock-20261214-v1.json"
PARENT_SHA = "4894c019a64cac120615e080c56de91c6f28f68336b851fd2fe76185a93a8089"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AFTERSHOCK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ddc82fc98cb6a7acd1347fe72a6226341d5a65d0bfb974221ca7b3bdd83b1c77"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    reports = json.loads(_verified(SOURCE, doc["inputs"][SOURCE.name]))["sources"]
    views = ((*books, reports), (*books[::-1], reports))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    for s, r in results.items():
        for group in ("results", "transfer"):
            for name, g in r[group].items():
                for period in ("all", "recent"):
                    prior = doc["publication_proxy"][s][group][name][period]
                    if (
                        g[period]["scores"]["D"] != prior["scores"]["B"]
                        or g[period]["pairs"]["D-N"] != prior["pairs"]["B-N"]
                    ):
                        raise ValueError("different warning calls")
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_aftershock"
    )


if __name__ == "__main__":
    run(build)
