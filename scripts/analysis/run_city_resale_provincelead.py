"""Matched province lead study using the exact contemporary evidence calendar."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_provinceflow import read
from .city_resale_provinceflow import replay as contemporary
from .city_resale_provincelead import PAIRS, audit, replay, timing
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-provinceflow-20261215-v1.json"
PARENT_SHA = "e656403426b66669e7e12b14396753be543e17e221743157b22b5856f141c2ca"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PROVINCELEAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f06a26402546ccd383c7f1151c05a5a534428a784e157fa3cf14b03bcf762c2d"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    banks = read()
    past = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "publication_proxy"
    ]
    results = {}
    for s, key, rows, cal, _ in panels(doc, proxy, markets, books):
        prior = doc["publication_proxy"][s]["results"][key]
        baseline, ledger, clock = contemporary(
            rows, cal, banks, past[s]["results"][key]["ledger"]
        )
        if ledger != prior["ledger"] or clock != prior["calendar"]:
            raise ValueError("changed common calendar")
        seq, tape = replay(baseline, cal, banks, clock)
        z = evaluate(seq, tape, PAIRS, "P", "B", "BNJK", "ALCQ")
        if any(
            z[tag]["scores"][a] != prior[tag]["scores"][a]
            for tag in ("all", "recent")
            for a in "BNJK"
        ):
            raise ValueError("unmatched controls")
        z.update(provinces=audit(seq, tape), timing=timing(tape))
        if z["timing"]["actual"] != z["all"]["pairs"]["P-B"]["net"]:
            raise ValueError("wrong selection count")
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("primary", "joint"):
            g["checks"][key] = z["passes"] and z["timing"]["excess"] > 0
        if key in ("joint", "market16"):
            for p, v in z["provinces"].items():
                if v["n"]:
                    g["checks"][key + "_" + p] = v["net"] > 0 and v["mae_delta_pp"] <= 0
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_provincelead"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
