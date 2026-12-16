"""Test whether local price history can identify a false recovery."""

from .city_fold_harness import run
from .city_resale_overhang import PAIRS, matched, replay, subset
from .city_reversal_metrics import paired
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-spellscale-20261215-v1.json"
PARENT_SHA = "14b7deaeb7a83a5c74b769cb6b8b6641549edb08e3eae9247b9f1b2a951fdd19"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OVERHANG_PROTOCOL_20261215.md"
PROTOCOL_SHA = "a9216f1c5318dd6452018157e8aebd225975c45efef926ed6b540bff0ad03433"


def study(seq, prior):
    records = [c["record"] for w in seq for c in w["cities"].values() if c["record"]]
    z = evaluate(seq, records, PAIRS, "P", "L", "LBNJK", "")
    for tag, n in (("all", len(seq)), ("recent", 70)):
        a = z[tag]
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "LBNJK"):
            raise ValueError("different baseline")
        a["matched"] = matched([e for e in records if e["origin"] >= seq[-n]["origin"]])
        if a["matched"]["net"] != a["pairs"]["P-L"]["net"]:
            raise ValueError("unmatched net")
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results: dict[str, dict] = {}
    index: dict[str, dict] = {}
    for s, key, rows, cal in baselines(doc, proxy, markets, books):
        seq = (
            subset(rows, index[s])
            if key in ("primary", "external")
            else replay(rows, cal)
        )
        if key == "joint":
            index[s] = {w["origin"]: w for w in seq}
        z = study(seq, doc["publication_proxy"][s]["results"][key])
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("joint", "primary"):
            g["checks"][key] = z["passes"]
        if key in ("external", "market16"):
            g["checks"][key] = wins(z["all"]["pairs"]["P-L"])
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
            g["checks"]["without_bj_sz"] = wins(z["without_bj_sz"])
            for tag in ("all", "recent"):
                scores = z[tag]["scores"]
                g["checks"][tag + "_controls"] = (
                    all(scores["P"]["hits"] > scores[a]["hits"] for a in "OYD")
                    and z[tag]["matched"]["excess"] > 0
                )
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_overhang"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
