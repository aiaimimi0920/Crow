"""Audit a within-size peer signal against bargaining reports and both signings panels."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_bargain import records, votes
from .city_resale_modelclash import stress
from .city_resale_relativebid import ARMS, agreement, replay
from .city_resale_signedrelease import SIGNING
from .run_city_regime import _verified
from .run_city_resale_bargain import PARENT as CLOCK
from .run_city_resale_bargain import baselines
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bargain-20261215-v1.json"
PARENT_SHA = "af0f6756e457fd0f5ed63222ceeacf3cd390419b482da8e88101da1456da8037"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RELATIVEBID_PROTOCOL_20261215.md"
PROTOCOL_SHA = "2aeca31991a655f84fe25c2a4603473416b166f54978bf0d96e2c6a6ace3610f"
PAIRS = tuple(a + "-F" for a in ARMS if a != "R") + (
    "R-K",
    "S-K",
    "S-N",
    "F-K",
    "F-N",
    "K-N",
)


def evaluate(rows, prior, ledger, matches):
    full = agreement(matches)
    out = {
        "ledger": ledger,
        "matches": matches,
        "agreement": full,
        "rising": agreement([r for r in matches if r["volume"] > 0]),
    }
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][k] != prior[tag]["scores"][k] for k in "FKN"):
            raise ValueError("different controls")
        gates[tag] = all(
            z["pairs"]["S-" + k]["net"] > 0
            and z["pairs"]["S-" + k]["mae_delta_pp"] <= 0
            for k in "FKN"
        )
        out[tag] = z
    z = out["all"]
    s = out["stress"] = stress(rows, "S", "F")
    gates["stress"] = min(s["spaced"], s["drop_two"]) > 0
    gates["intervals"] = all(
        v["S-F"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
    )
    gates["controls"] = all(s["net"] > z["pairs"][k + "-F"]["net"] for k in "GAI")
    gates["proxy"] = (
        2 * full["S"]["none"] < len(matches)
        and full["S"]["same"] > full["S"]["opposite"]
    )
    if all(k in z["by_city"] for k in SIGNING):
        gates["transfer"] = all(z["by_city"][k]["S-F"]["net"] > 0 for k in SIGNING)
    return {**out, "gates": gates}


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    parent = json.loads(_verified(OUTPUT_ROOT / CLOCK, doc["inputs"][CLOCK]))
    bands = sizes(doc, books)[0]
    news = {}
    for t, rs in records().items():
        v = votes(rs, t)
        if v["D"] and v["V"]:
            news[t] = {"firm": v["D"], "volume": v["V"]}
    results = {}
    base = {**doc, "publication_proxy": parent["publication_proxy"]}
    for stage, key, rows, restored, ref in baselines(base, proxy, markets, books):
        if rows[-1]["issued_on"] >= doc["news_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        prior = doc["publication_proxy"][stage]["results"][key]
        seq, ledger, matches = replay(
            stage, rows, restored, ref["ledger"], books[0], bands, news
        )
        z = evaluate(seq, prior, ledger, matches)
        group = results.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][key] = z
        if key in ("primary", "joint"):
            if [r["origin"] for r in matches] != sorted(news):
                raise ValueError("missing bargaining matches")
            group["checks"][key] = all(z["gates"].values())
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_relativebid"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
