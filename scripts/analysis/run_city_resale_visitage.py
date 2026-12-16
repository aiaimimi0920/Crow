"""Evaluate fresh viewing reports on both the original and refilled signing histories."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_visitage import (
    ACQUIRED,
    DIGEST,
    PAIRS,
    SOURCE,
    orders,
    replay,
    sources,
    timing,
)
from .run_city_regime import _verified
from .run_city_resale_bargain import PARENT as CLOCK
from .run_city_resale_bargain import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-showing-20261215-v1.json"
PARENT_SHA = "0adcb01030355549d2f4d28dc836913766c062aba0679a5a32eed2ed15eb7423"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VISITAGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "2d534bb30f88af72c2b36e434500f5996b55691a9d37463b9f31e8f0bbed8213"


def study(seq, ledger, parent, refill):
    stats = {
        "ledger": ledger,
        "timing": timing(ledger),
        "stress": stress(seq, "B", "F"),
    }
    for tag, ws in (("all", seq), ("recent", seq[-70:])):
        z = summarize(ws, PAIRS)
        if (
            any(z["scores"][a] != parent[tag]["scores"][a] for a in "NJK")
            or z["scores"]["F"] != refill[tag]["scores"]["F"]
        ):
            raise ValueError("changed volume, loan or signing controls")
        stats[tag] = z
    z = stats["all"]
    if sum(v["net"] for v in stats["timing"].values()) != z["pairs"]["B-F"]["net"]:
        raise ValueError("different timing sample")
    return stats


def check(stats):
    z = stats["all"]
    for k in "FJKN":
        p = "B-" + k
        for tag in ("all", "recent"):
            pair = stats[tag]["pairs"][p]
            if pair["net"] <= 0 or pair["mae_delta_pp"] > 0:
                return False
        if any(b[p]["hit_delta_pp"][0] <= 0 for b in z["intervals"].values()):
            return False
    s = stats["stress"]
    return min(s["spaced"], s["drop_two"], z["pairs"]["G-F"]["net"]) > 0 and all(
        s["net"] > z["pairs"][a + "-F"]["net"] for a in "PZR"
    )


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SOURCE: DIGEST})
    prior = json.loads(_verified(OUTPUT_ROOT / CLOCK, doc["inputs"][CLOCK]))
    base = {**doc, "publication_proxy": prior["publication_proxy"]}
    old, new = sources()
    schedules = {
        s: orders(proxy["primary"][s]["windows"], old, new)
        for s in ("initial", "revision")
    }
    results = {}
    for s, key, rows, restored, ref in baselines(base, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(ACQUIRED, doc["news_available_at"])[:10]:
            raise ValueError("review retrieval overlap")
        seq, ledger = replay(rows, restored, schedules[s])
        stats = study(seq, ledger, doc["publication_proxy"][s]["results"][key], ref)
        group = results.setdefault(s, {"results": {}, "checks": {}})
        group["results"][key] = stats
        if key in ("primary", "joint"):
            group["checks"][key] = check(stats)
        if key == "joint":
            v = stats["all"]["by_city"]["深圳"]["B-F"]
            group["checks"]["shenzhen"] = v["net"] > 0 and v["mae_delta_pp"] <= 0
    if len(results) != 2 or any(
        len(g["results"]) != 5 or len(g["checks"]) != 3 for g in results.values()
    ):
        raise ValueError("missing viewing panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_visitage"
    )
    out.update(news_available_at=ACQUIRED, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
