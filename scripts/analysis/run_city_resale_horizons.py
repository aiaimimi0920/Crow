"""Replay both scheduled forecasts against corrected contemporaneous inputs."""

from . import city_resale_horizons as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-identity-20261214-v1.json"
PARENT_SHA = "312889f9eeb41f8cfc461b2745b436432742d69707ee7e924d86a8aecd635ae3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HORIZONS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "aecdde30189425ba53fb066a6c5796e3df1381e986cbb04739b447a837bf1ead"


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
                        raise ValueError("different direct classifier")
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_horizons"
    )


if __name__ == "__main__":
    run(build)
