"""Check stability of release-to-release voting against random cohort boundaries."""

from . import city_resale_churn as churn
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_cycle_stress import join
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-handoff-20261214-v1.json"
PARENT_SHA = "a7b4f3d335d0564a67f28f9fc89da653698443f30a66c4610293e5e14ff8b6df"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CHURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "026b49f5c44b1a14bb0be47e5749288dbba5178cc99ae8a52273f359c065019f"


def reproduce(result, prior, pairs):
    for group in ("results", "transfer"):
        for name, z in result[group].items():
            for period in ("all", "recent"):
                expected = prior[group][name][period]
                for current, old in pairs.items():
                    if (
                        z[period]["scores"][current] != expected["scores"][old]
                        or z[period]["pairs"][current + "-N"]
                        != expected["pairs"][old + "-N"]
                    ):
                        raise ValueError("different handoff control")


def compare(doc, proxy, markets, model, pairs, extra=None):
    seq = {s: proxy["primary"][s]["windows"][-156:] for s in STAGES}
    joint = {s: join(proxy, s) for s in STAGES}
    results = {}
    for stage in STAGES:
        other = "revision" if stage == "initial" else "initial"
        books = [
            (
                stage,
                seq,
                {
                    "joint": joint[other],
                    "simple": panel["primary"][other]["windows"],
                    "current": panel["primary"][stage]["windows"],
                },
            )
            for panel in (markets["market52"], markets["market16"])
        ]
        if extra is not None:
            books = [(book, extra[i]) for i, book in enumerate(books)]
        prior = doc["publication_proxy"][stage]
        result = evaluate(stage, proxy, markets, books, prior, model)
        reproduce(result, prior, pairs)
        results[stage] = result
    return results


def build():
    doc, proxy, markets, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = compare(doc, proxy, markets, churn, {"D": "L"})
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_churn")


if __name__ == "__main__":
    run(build)
