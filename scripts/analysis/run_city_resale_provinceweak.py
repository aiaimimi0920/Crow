"""Compare persistent regional lag against equally dated local and lending signals."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_provinceweak import PAIRS, audit, clocks, replay
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_ridership import FACTS
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-provincelead-20261215-v1.json"
PARENT_SHA = "28a667c60811b932c490f0d050d68f55ac061268c8af28b77e83185cace3b327"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PROVINCEWEAK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d6ea0b105e9dcd34471d6648e8a584adee7ebe323641f2a0f91762137035af7c"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    regions = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))[
        "regions"
    ]
    past = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    mapping, lookup = clocks(books, regions)
    results = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        prior = doc["publication_proxy"][s]["results"][key]
        seq, tape = replay(
            rows,
            past[s]["results"][key]["ledger"],
            prior["ledger"],
            regions,
            lookup,
            mapping,
        )
        z = evaluate(seq, tape, PAIRS, "P", "B", "BNKJ", "ALQ")
        for tag in ("all", "recent"):
            scores = z[tag]["scores"]
            ref = prior[tag]["scores"]
            if any(scores[a] != ref[a] for a in "BNKJ") or scores["C"] != ref["A"]:
                raise ValueError("unmatched comparisons")
        z.update(audit(seq, tape, mapping))
        g = results.setdefault(s, {"results": {}, "checks": {}, "warnings": {}})
        g["results"][key] = z
        if key in ("primary", "joint"):
            g["checks"][key] = z["passes"]
        if key in ("joint", "external", "market16"):
            v = z["outside"] if key == "joint" else z["all"]["pairs"]["P-B"]
            g["checks"][key + "_transfer"] = v["net"] > 0 and v["mae_delta_pp"] <= 0
        if key in ("joint", "market16"):
            for tag, entry in z["watch"].items():
                if tag.startswith("all") or (
                    tag.startswith("outside") and key == "joint"
                ):
                    g["warnings"][key + "_" + tag] = entry["passes"]
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_provinceweak"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        warning_passed=all(all(g["warnings"].values()) for g in results.values()),
    )
    return out


if __name__ == "__main__":
    run(build)
