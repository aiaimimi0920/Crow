"""Test joint local decline in leaders and same-month nonleaders."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_dualleader import prices
from .city_resale_leaderbase import replay as reconstruct
from .city_resale_leaderdrift import PAIRS, matched, replay, without_haikou
from .city_resale_leaderfreeze import episodes
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import BASE, DUAL, check, wins
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-leaderfreeze-20261215-v1.json"
PARENT_SHA = "0ad025f55fed4d29f8e39a36297aa30ca0f1a8f3ac9cdb343cf4def26ac37439"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADERDRIFT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e5b02ff00d6921d6a971989b7f4342f199feb5b59192146fc45b6274ac13963a"


def study(seq, tape, others, prior):
    z = evaluate(seq, tape, PAIRS, "P", "B", "BNJK", "")
    if [(e["city"], e["origin"], e["truth"]) for e in tape] != [
        (e["city"], e["origin"], e["truth"]) for e in prior["ledger"]
    ]:
        raise ValueError("different leader actions")
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "BNJKL"):
            raise ValueError("unmatched baseline")
    z["episodes"] = {a: episodes(tape, a) for a in "LP"}
    z["nonleaders"] = matched(others)
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    past, dual, base = [
        json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]
        for name in (EVENTS, DUAL, BASE)
    ]
    pairs = calendars(doc, books)
    series = [prices(pair) for pair in pairs]
    results = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        small = key == "market16"
        original, ledger = reconstruct(
            rows,
            pairs[small],
            series[small],
            past[s]["results"][key]["ledger"],
            dual[s]["results"][key]["ledger"],
        )
        if ledger != base[s]["results"][key]["ledger"]:
            raise ValueError("different opportunities")
        seq, tape, others = replay(original, pairs[small])
        z = study(seq, tape, others, doc["publication_proxy"][s]["results"][key])
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        check(g, key, z, seq)
        if key == "joint":
            z["without_haikou"] = without_haikou(seq)
            g["checks"]["without_haikou"] = wins(z["without_haikou"])
            for tag in ("all", "recent"):
                g["checks"][tag + "_month"] = z[tag]["pairs"]["P-M"]["net"] > 0
        if key in ("joint", "market16"):
            delta = z["nonleaders"]["delta_pp"]
            g["checks"][key + "_nonleaders"] = delta is not None and delta > 0
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leaderdrift"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
