"""Check overlap without re-optimizing the local contract rules."""

from .city_fold_harness import run
from .city_resale_localstride import evaluate
from .run_city_resale_localbreak import frozen
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localcredit-20261214-v1.json"
PARENT_SHA = "b1f764d71975fdb0a43b9de7112f91613fb5237cfb3d5b1ab276c4f9af17d420"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALSTRIDE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7166183b0f2dbf156a6793311c77d10d71c95e9e79bbbe88e21a94e326acc529"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = {}
    for stage, name, merged, peers, _ in frozen(doc, proxy, markets, books):
        prior = doc["publication_proxy"][stage]["results"][name]
        group = result.setdefault(
            stage, {"results": {}, "checks": {"diagnostic_only": False}}
        )
        group["results"][name] = evaluate(merged, peers, prior)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localstride"
    )


if __name__ == "__main__":
    run(build)
