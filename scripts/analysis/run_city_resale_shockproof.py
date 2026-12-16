"""Replay the robust transfer rule and audit remaining gains on unchanged calls."""

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_shockproof import PAIRS, STRESS, replay, sensitivity, subset
from .city_reversal_metrics import paired
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-splitmoney-20261215-v2.json"
PARENT_SHA = "3c7730efb084b50e13eae4d24328e27119d3437d7d6024836d6ab72bd3bd7041"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHOCKPROOF_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1df6c5b1483e31340a64e9fbc13e76ffe881a6b86ff295a290b8d475ea6d61cb"


def study(seq, prior):
    log = [c["choice"] for w in seq for c in w["cities"].values() if c["choice"]]
    z = evaluate(seq, log, PAIRS, "P", "L", "LBNJK", "")
    for tag, rows in (("all", seq), ("recent", seq[-70:])):
        a = z[tag]
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "LBNJK"):
            raise ValueError("different prior scores")
        a["shocks"] = {p: sensitivity(rows, p) for p in STRESS}
    z["without_bj_sz"] = paired(
        [c for w in seq for k, c in w["cities"].items() if k not in ("北京", "深圳")],
        "P",
        "L",
    )
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results: dict[str, dict] = {}
    index: dict[str, dict] = {}
    small = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
    for s, key, rows, _ in baselines(doc, proxy, markets, books):
        if key in ("primary", "external"):
            seq = subset(rows, index[s])
        elif key == "market16":
            seq = replay(rows, small, set(small.values()))
        else:
            ids = {
                k: g for g, q in proxy.items() for k in q[s]["windows"][-1]["cities"]
            }
            seq = replay(rows, ids, TRAIN)
            if key == "joint":
                index[s] = {w["origin"]: w for w in seq}
        z = study(seq, doc["publication_proxy"][s]["results"][key])
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("primary", "joint"):
            g["checks"][key] = z["passes"]
        if key in ("external", "market16"):
            g["checks"][key] = wins(z["all"]["pairs"]["P-L"])
        if key == "joint":
            scores = z["all"]["scores"]
            g["checks"]["controls"] = all(
                scores["P"]["hits"] > scores[a]["hits"] for a in "RSA"
            )
            g["checks"]["without_bj_sz"] = wins(z["without_bj_sz"])
    if set(results) != {"initial", "revision"} or any(
        len(g["results"]) != 5 for g in results.values()
    ):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shockproof"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
