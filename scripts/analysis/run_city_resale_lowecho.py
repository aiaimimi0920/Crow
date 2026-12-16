"""Keep the annual leader baseline fixed while testing low-price reversals."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_dualleader import prices
from .city_resale_leaderbase import replay as reconstruct
from .city_resale_leaderfreeze import episodes
from .city_resale_leadgap import calendars
from .city_resale_lowecho import PAIRS, cross, funnel, replay
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import BASE, DUAL, wins
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-leaderdepth-20261215-v1.json"
PARENT_SHA = "e6354026bd475e5edf201c80d903a01011bce2ad98ae6d7bf4cd263f446f3c2b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOWECHO_PROTOCOL_20261215.md"
PROTOCOL_SHA = "af6553f946fc0929b86951ead2d96a99f8101d3bccfeb52cf55b6f96e373c0dd"


def baselines(doc, proxy, markets, books):
    past, dual, base = [
        json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]
        for name in (EVENTS, DUAL, BASE)
    ]
    pairs = calendars(doc, books)
    series = [prices(pair) for pair in pairs]
    for s, key, rows, cal, _ in panels(doc, proxy, markets, books):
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
        yield s, key, original, cal


def study(seq, tape, prior):
    z = evaluate(seq, tape, PAIRS, "P", "L", "LBNJK", "")
    for tag in ("all", "recent"):
        panel = z[tag]
        if any(panel["scores"][a] != prior[tag]["scores"][a] for a in "LBNJK"):
            raise ValueError("different paired scores")
    z["episodes"] = episodes(tape, "P")
    z["funnel"] = {
        tag: funnel([e for e in tape if e["origin"] >= seq[-n]["origin"]])
        for tag, n in (("all", len(seq)), ("recent", 70), ("last32", 32))
    }
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {}
    views = {}
    for s, key, rows, cal in baselines(doc, proxy, markets, books):
        seq, tape = replay(rows, cal)
        z = study(seq, tape, doc["publication_proxy"][s]["results"][key])
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        checks = g["checks"]
        if key in ("primary", "joint"):
            checks[key] = z["passes"]
        if key in ("joint", "market52"):
            views[s, key] = seq
        if key == "joint":
            z["without_bj_sz"] = paired(
                [
                    c
                    for w in seq
                    for k, c in w["cities"].items()
                    if k not in ("北京", "深圳")
                ],
                "P",
                "L",
            )
            checks["without_bj_sz"] = wins(z["without_bj_sz"])
            for tag in ("all", "recent"):
                h = z[tag]
                checks[tag + "_controls"] = all(
                    h["scores"]["P"]["hits"] > h["scores"][a]["hits"] for a in "FRDSTQ"
                )
                checks[tag + "_matched"] = (
                    h["pairs"]["P-L"]["net"] > z["funnel"][tag]["expected"]
                )
        if key in ("external", "market16"):
            checks[key] = wins(z["all"]["pairs"]["P-L"])
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    for s, g in results.items():
        z = g["results"]["joint"]
        z["shared"] = cross(views[s, "joint"], views[s, "market52"], z["ledger"])
        g["checks"]["shared"] = wins(z["shared"]["paired"])
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lowecho")
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
