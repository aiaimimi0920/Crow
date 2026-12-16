"""Replay both scheduled forecasts against corrected contemporaneous inputs."""

from . import city_resale_tilt as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-horizons-20261214-v1.json"
PARENT_SHA = "c53136f6cfb011bac66f0a91cf4e8cf5df894c4c372a555ca54ac23f4932a271"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TILT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "6ecedd2c05c9b9f8325e7940c923718f5f1e4474f5579af31bf53b860e32c2a7"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = {
        s: evaluate(
            s, proxy, markets, (books, books[::-1]), doc["publication_proxy"][s], model
        )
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
                        raise ValueError("different segmented forecast")
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_tilt")


if __name__ == "__main__":
    run(build)
