"""Replay both scheduled forecasts against corrected contemporaneous inputs."""

from . import city_resale_identity as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-window-20261214-v1.json"
PARENT_SHA = "6ffccd25b4125b5df9e9df7dfabe8cc3da2322aaacfef93502ab95b8b8e8bd9b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_IDENTITY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f65216ddab3553d75f72f18af1a164b7769c4d39480991eb682fe713d0ffeb9d"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = {
        s: evaluate(
            s, proxy, markets, (books, books[::-1]), doc["publication_proxy"][s], model
        )
        for s in STAGES
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_identity"
    )


if __name__ == "__main__":
    run(build)
