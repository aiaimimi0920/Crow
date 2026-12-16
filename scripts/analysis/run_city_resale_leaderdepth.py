"""Audit every fixed number of blockers without selecting a best model."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_dualleader import prices
from .city_resale_leaderbase import replay as reconstruct
from .city_resale_leaderdepth import PAIRS, admissible, replay, sweep
from .city_resale_leaderdrift import without_haikou
from .city_resale_leaderfreeze import episodes, without_pair
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import BASE, DUAL, wins
from .run_city_resale_peakcover import panels
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-leaderdrift-20261215-v1.json"
PARENT_SHA = "118cfcdb108ab94d498840ea564a1d17b55b9727de9cd9838a6340198bec3e19"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LEADERDEPTH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "54ce839e11c523b775541b85b485eb35d2bac22517b27c71586f6f5e137214fc"


def study(seq, tape, prior, rivals):
    z = evaluate(seq, tape, PAIRS, "P", "B", "BNJK", "")

    def actions(data):
        return [(e["city"], e["origin"], e["truth"]) for e in data if "L" in e["flags"]]

    if (
        actions(tape) != actions(prior["ledger"])
        or len(tape) - len(prior["ledger"]) != prior["nonleaders"]["eligible"]
    ):
        raise ValueError("mismatched eligibility")
    for tag in ("all", "recent"):
        panel = z[tag]
        if any(panel["scores"][a] != prior[tag]["scores"][a] for a in "BNJKL"):
            raise ValueError("unmatched baseline")
        events = [e for e in tape if e["origin"] >= panel["first"]]
        panel["sweep"] = sweep(events, panel["n"], rivals)
        for a, idx in zip("LPRF", (1, 2, 3, -1), strict=True):
            ref = panel["pairs"][a + "-B"]
            cut = panel["sweep"]["limits"][idx]
            if any(
                abs(ref[k] - cut[k]) > 1e-10 for k in ("gained", "lost", "mae_delta_pp")
            ):
                raise ValueError("limit sweep disagrees")
    z["episodes"] = {a: episodes(tape, a) for a in "LP"}
    return z


def check(g, key, z, seq):
    checks = g["checks"]
    if key in ("external", "market16"):
        checks[key] = wins(z["all"]["pairs"]["P-B"])
    if key not in ("primary", "joint"):
        return
    checks[key + "_baseline"] = z["passes"]
    for tag in ("all", "recent"):
        pair = z[tag]["pairs"]
        p = pair["P-L"]
        checks[key + "_" + tag + "_L"] = (
            p["net"] >= int(key == "joint") and p["mae_delta_pp"] <= 0
        )
        if key == "joint":
            checks[tag + "_controls"] = all(pair["P-" + a]["net"] > 0 for a in "RFS")
    if key == "joint":
        z["without_bj_sz"] = without_pair(seq)
        z["without_haikou"] = without_haikou(seq)
        checks["without_bj_sz"] = wins(z["without_bj_sz"]["P-B"])
        checks["without_haikou"] = wins(z["without_haikou"])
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
        seq, tape = replay(original, pairs[small], series[small])
        z = study(
            seq, tape, doc["publication_proxy"][s]["results"][key], 15 if small else 51
        )
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        check(g, key, z, seq)
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_leaderdepth"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        admissible=admissible(results),
    )
    return out


if __name__ == "__main__":
    run(build)
