"""Separate local breakouts from reversals already priced by N."""

from . import city_resale_reclaim as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-swing-20261214-v1.json"
PARENT_SHA = "66c20b9d38f741c9d437bea4188335790fc37158e38180e1004419b52077780f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RECLAIM_PROTOCOL_20261214.md"
PROTOCOL_SHA = "61243e783068c6ef3cbe95687a82c1a367ec7a7a227eb59e991b3c0a7521e233"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = {}
    for s in STAGES:
        simple = {
            w["origin"]: w["cities"]
            for w in markets["market52"]["primary"][s]["windows"]
        }
        views = ((*books, simple), (*books[::-1], None))
        ref = doc["publication_proxy"][s]
        r = evaluate(s, proxy, markets, views, ref, model)
        for key in ("results", "transfer"):
            for name, g in r[key].items():
                for p in ("all", "recent"):
                    if g[p]["scores"]["X"] != ref[key][name][p]["scores"]["M"]:
                        raise ValueError("unmatched prior intervention")
        for p in ("all", "recent"):
            overlap = r["results"]["joint"][p]["audit"]["overlap"]
            scores = r["transfer"]["market52"][p]["pairs"]["X-N"]
            for field in ("gained", "lost"):
                if sum(z[field] for z in overlap.values()) != scores[field]:
                    raise ValueError("unmatched changes across models")
        results[s] = r
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_reclaim"
    )


if __name__ == "__main__":
    run(build)
