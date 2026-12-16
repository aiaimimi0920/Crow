"""Test pre-rebound ranking and distinguish alert capture from sign changes."""

from .city_fold_harness import run
from .city_resale_leaderfreeze import episodes
from .city_resale_lowpivot import PAIRS, budget, replay
from .city_reversal_metrics import paired
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-lowecho-20261215-v1.json"
PARENT_SHA = "1d7b803892555f780addbb1eadf70c74fc8f95855b38c9a7e11a98957ecab0e7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOWPIVOT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "63f1f922d2aa26b22f6e38c25a653f59f0ecd279df4b72fe507dd8b767c69949"


def study(seq, tape, prior, full):
    z = evaluate(seq, tape, PAIRS, "P", "L", "LBNJK", "")
    for tag in ("all", "recent"):
        panel = z[tag]
        if any(panel["scores"][a] != prior[tag]["scores"][a] for a in "LBNJK"):
            raise ValueError("different paired scores")
    expected = [
        (e["origin"], e["city"])
        for e in prior["ledger"]
        if e["ready"] and e["year"] < 1000 and e["last"] <= 1000
    ]
    if expected != [(e["origin"], e["city"]) for e in tape]:
        raise ValueError("different candidate pool")
    z["episodes"] = episodes(tape, "P")
    if full:
        z["alerts"] = {}
        for tag, n in (("all", len(seq)), ("recent", 70), ("last32", 32)):
            sample = [e for e in tape if e["origin"] >= seq[-n]["origin"]]
            z["alerts"][tag] = {k: budget(sample, k) for k in (1, 3)}
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {}
    index = {}
    for s, key, rows, cal in baselines(doc, proxy, markets, books):
        full = key in ("joint", "market52", "market16")
        seq, tape, lookup = replay(rows, cal, None if full else index[s])
        if key == "joint":
            index[s] = lookup
        z = study(seq, tape, doc["publication_proxy"][s]["results"][key], full)
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        checks = g["checks"]
        if key in ("primary", "joint"):
            checks[key] = z["passes"]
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
                h = z[tag]["scores"]
                checks[tag + "_controls"] = all(
                    h["P"]["hits"] > h[a]["hits"] for a in "DRFSAMW"
                )
        if key in ("external", "market16"):
            checks[key] = wins(z["all"]["pairs"]["P-L"])
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lowpivot"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
