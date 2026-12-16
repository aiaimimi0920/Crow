"""Evaluate report-month signals without treating cities as independent time draws."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_askpress import (
    DIGEST,
    LOCAL,
    MANIFEST,
    OUTSIDE,
    PAIRS,
    local,
    outside,
    reports,
    schedule,
)
from .city_resale_modelclash import stress
from .city_reversal_metrics import paired
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-selldown-20261215-v1.json"
PARENT_SHA = "f57409a1e9e14c9d017dc1c24d6774b85e86ccf98cf9106f6a0a4f6076970129"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ASKPRESS_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b87d92b5cce318483d5f528115a0a22acc0aaef1bab27a7f361ce3a3d8ecb49a"


def evaluate(seq, ledger, pairs, main, ref, others, singles):
    stats = {"ledger": ledger}
    check = True
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, pairs)
        stats[tag] = z
        for b in others:
            p = z["pairs"][main + "-" + b]
            check &= p["net"] > 0 and p["mae_delta_pp"] <= 0
    z = stats["all"]
    for b in others:
        check &= all(
            v[main + "-" + b]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
        )
    check &= all(z["scores"][main]["hits"] > z["scores"][s]["hits"] for s in singles)
    sub = [
        c
        for w in seq
        if not (
            "2024-09" <= w["origin"] < "2024-11" or "2025-12" <= w["origin"] < "2026-05"
        )
        for c in w["cities"].values()
    ]
    st = stats["stress"] = {
        **stress(seq, main, ref),
        "without_rallies": paired(sub, main, ref),
    }
    stats["passes"] = (
        check and min(st["spaced"], st["drop_two"], st["without_rallies"]["net"]) > 0
    )
    return stats


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: DIGEST})
    articles = reports()
    selected, status = schedule(
        articles, [w["origin"] for w in proxy["primary"]["initial"]["windows"]]
    )
    results = {}
    for s, key, rows, cal, _ in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(r["acquired"] for r in articles)[:10]:
            raise ValueError("review retrieval clock")
        prior = doc["publication_proxy"][s]["results"][key]
        seq, tape, cross = local(rows, prior["ledger"], selected)
        z = evaluate(seq, tape, PAIRS, "P", "F", "FBNJK", "VDY")
        if any(
            z[tag]["scores"][a] != prior[tag]["scores"][a]
            for tag in ("all", "recent")
            for a in "FBNJK"
        ):
            raise ValueError("unmatched forecasts")
        z["transfer"] = cross
        group = results.setdefault(s, {"results": {}, "checks": {}, "outside": {}})
        group["results"][key] = z
        if key in ("joint", "primary"):
            group["checks"][key] = z["passes"]
        if key in ("joint", "market16"):
            seq, tape = outside(rows, cal, selected)
            trial = evaluate(seq, tape, OUTSIDE, "R", "J", "J", "SH")
            group["outside"][key] = trial
            group["checks"]["alert_" + key] = trial["passes"]
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panel")
    for g in results.values():
        for k in LOCAL:
            g["checks"][k] = (
                g["results"]["joint"]["all"]["by_city"][k]["P-F"]["net"] > 0
            )
        for label in ("gz", "weekly"):
            transfer = [
                g["results"][k]["transfer"][label] for k in ("joint", "market16")
            ]
            g["checks"][label] = (
                sum(v["net"] for v in transfer) > 0
                and sum(v["n"] * (v["mae_delta_pp"] or 0) for v in transfer) <= 0
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_askpress"
    )
    module = "scripts/analysis/city_resale_askpress_source.py"
    out["code_sha256"][module] = sha256((ROOT / module).read_bytes()).hexdigest()
    out.update(
        selected=selected,
        status=status,
        news_available_at=max(r["acquired"] for r in articles),
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
