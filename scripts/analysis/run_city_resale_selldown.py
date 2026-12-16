"""Reproduce the locked monthly and weekly clocks before testing a volume restriction."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_selldown import PAIRS, replay, verify_events
from .city_resale_signrefill import CITY, histories, sources
from .city_resale_twinprice import reports, schedule
from .city_reversal_metrics import paired
from .run_city_local_cashflow import SOURCE, SZ
from .run_city_regime import _verified
from .run_city_resale_bargain import PARENT as CLOCK
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import load

PARENT = "city-resale-twinprice-20261215-v1.json"
PARENT_SHA = "d48d5151b1be6f75e7541ea115674f2e89abff7651912afd0aaea8ab8d37d73c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SELLDOWN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "8a343d2b096c559aef9dfff860a60f423c65a5e9a4cc446bc70dfd1ee7115b96"


def study(seq, ledger, cross, ref):
    stats = {"ledger": ledger, "transfer": cross}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][k] != ref[tag]["scores"][k] for k in "NJKF"):
            raise ValueError("changed baseline")
        stats[tag] = z
    outside = [
        c
        for w in seq
        if not (
            "2024-09" <= w["origin"] < "2024-11" or "2025-12" <= w["origin"] < "2026-05"
        )
        for c in w["cities"].values()
    ]
    stats["stress"] = {
        k: {**stress(seq, "B", k), "without_rallies": paired(outside, "B", k)}
        for k in "FJ"
    }
    return stats


def passes(stats):
    for key in "FJNK":
        p = "B-" + key
        for tag in ("all", "recent"):
            pair = stats[tag]["pairs"][p]
            if pair["net"] <= 0 or pair["mae_delta_pp"] > 0:
                return False
        if any(
            b[p]["hit_delta_pp"][0] <= 0 for b in stats["all"]["intervals"].values()
        ):
            return False
    return all(
        min(s["spaced"], s["drop_two"], s["without_rallies"]["net"]) > 0
        for s in stats["stress"].values()
    )


def transfer(groups):
    net = sum(g["S"]["net"] for g in groups)
    return (
        net > 0
        and all(net > sum(g[a]["net"] for g in groups) for a in "OA")
        and sum(g["S"]["n"] * (g["S"]["mae_delta_pp"] or 0) for g in groups) <= 0
    )


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    old = history(doc)[0]
    new = {**old, CITY: histories(old[CITY], sources())["S"]}
    raw = {CITY: read(SOURCE.name)["sources"][CITY], "深圳": read(SZ.name)["sources"]}
    loans = {k: {v["observation_month"]: v for v in rs} for k, rs in raw.items()}
    if any(len(loans[k]) != len(rs) for k, rs in raw.items()):
        raise ValueError("duplicate credit")
    reference = read(CLOCK)["publication_proxy"]
    weekly = load(doc)
    rs = reports()
    articles = {
        s: schedule(proxy["primary"][s]["windows"], rs)[0]
        for s in ("initial", "revision")
    }
    results = {}
    for s, key, rows, cal, peers in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(r["acquired"] for r in rs)[:10]:
            raise ValueError("review article clock")
        seq, ledger, cross = replay(
            rows, peers, cal, old, new, loans, weekly, articles[s]
        )
        verify_events(ledger, reference[s]["results"][key]["ledger"])
        stats = study(seq, ledger, cross, doc["publication_proxy"][s]["results"][key])
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = stats
        if key in ("primary", "joint"):
            g["checks"][key] = passes(stats)
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panel")
    for g in results.values():
        z = g["results"]
        for city in ("北京", "深圳"):
            g["checks"][city] = z["joint"]["all"]["by_city"][city]["B-F"]["net"] > 0
        for label in ("gz", "weekly"):
            g["checks"][label] = transfer(
                [z[k]["transfer"][label] for k in ("joint", "market16")]
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_selldown"
    )
    out["news_available_at"] = doc["news_available_at"]
    return out


if __name__ == "__main__":
    run(build)
