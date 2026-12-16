"""Validate the analogues on fixed calls without treating overlapping paths as separate votes."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_deed_limit import TRAIN
from .city_fold_harness import CITIES_NEW, NEW, run
from .city_resale_spellmatch import PAIRS, replay, subset
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_retailturn import BLEND
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-retailturn-20261215-v1.json"
PARENT_SHA = "882bb64a788dc282d1779660206c7c853d6ec4d06fdaa2c94b1106a416c2332b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPELLMATCH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e592b637a5531ba0ce603215900b1881adba420a0aba7f24bd9ebb3f47916559"


def study(seq, prior):
    events = [
        {"origin": w["origin"], "city": k, **v}
        for w in seq
        for k, c in w["cities"].items()
        if (v := c["spell"]) is not None
    ]
    z = evaluate(
        seq, [e for e in events if e["flags"]], PAIRS, "P", "L", "LBNJK", "CFM"
    )
    for tag, n in (("all", len(seq)), ("recent", 70)):
        a = z[tag]
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "LBNJK"):
            raise ValueError("different baseline")
        group = [e for e in events if e["origin"] >= seq[-n]["origin"]]
        a["spell"] = {
            "eligible": len(group),
            "wrong": sum(e["wrong"] for e in group),
            "matched": sum(e["matched"] for e in group),
            "matched_wrong": sum(e["matched"] and e["wrong"] for e in group),
            "actions": sum("P" in e["flags"] for e in group),
        }
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    old = json.loads(_verified(OUTPUT_ROOT / BLEND, doc["inputs"][BLEND]))[
        "publication_proxy"
    ]
    results = {}
    index = {}
    for s, key, rows, cal in baselines(doc, proxy, markets, books):
        if key in ("primary", "external"):
            seq = subset(rows, index[s])
        else:
            ids = {
                k: name
                for name, p in proxy.items()
                for k in p[s]["windows"][-1]["cities"]
            }
            train = TRAIN
            if key == "market16":
                ids = {k: i for i, names in enumerate((CITIES_NEW, NEW)) for k in names}
                train = set(ids.values())
            seq = replay(rows, cal, ids, train)
            if key == "joint":
                index[s] = {w["origin"]: w for w in seq}
        z = study(seq, old[s]["results"][key])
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
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_spellmatch"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
