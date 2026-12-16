"""Same-date comparisons with lagged peers, no new price releases."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_dualleader import prices
from .city_resale_leaderbase import replay as reconstruct
from .city_resale_leaderfreeze import PAIRS, breakdown, episodes, replay, without_pair
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderbase import PARENT as DUAL
from .run_city_resale_leadermatch import PARENT as BASE
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-leadermatch-20261215-v1.json"
PARENT_SHA = "fc90c758dbe148e0008fb94125681d0c8b76cd28a095f730081c87d87f6d5e9c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADERFREEZE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "79e3368565cd6f278a10d369f40048b7d43c6dfca34a1478ef521aea3fc83069"


def wins(v):
    return v["net"] > 0 and v["mae_delta_pp"] <= 0


def check(g, key, z, seq):
    checks = g["checks"]
    if key in ("external", "market16"):
        checks[key] = wins(z["all"]["pairs"]["P-B"])
    if key not in ("primary", "joint"):
        return
    checks[key + "_baseline"] = z["passes"]
    for tag in ("all", "recent"):
        panel = z[tag]
        p = panel["pairs"]["P-L"]
        checks[key + "_" + tag + "_L"] = (
            p["net"] >= int(key == "joint") and p["mae_delta_pp"] <= 0
        )
        if key == "joint":
            checks[tag + "_controls"] = all(
                panel["pairs"]["P-" + a]["net"] > 0 for a in "FRSQ"
            )
    if key == "joint":
        z["without_bj_sz"] = without_pair(seq)
        checks["without_bj_sz"] = wins(z["without_bj_sz"]["P-B"])
        checks["interval_L"] = all(
            v["P-L"]["hit_delta_pp"][0] > 0 for v in z["all"]["intervals"].values()
        )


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
        prior = base[s]["results"][key]
        small = key == "market16"
        original, ledger = reconstruct(
            rows,
            pairs[small],
            series[small],
            past[s]["results"][key]["ledger"],
            dual[s]["results"][key]["ledger"],
        )
        if ledger != prior["ledger"]:
            raise ValueError("different opportunities")
        seq, tape = replay(original, series[small])
        z = evaluate(seq, tape, PAIRS, "P", "B", "BNJK", "")
        for tag in ("all", "recent"):
            if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "BNJKL"):
                raise ValueError("unmatched baseline")
        z["episodes"] = {a: episodes(tape, a) for a in "LP"}
        z["pf"] = breakdown(tape)
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        check(g, key, z, seq)
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leaderfreeze"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
