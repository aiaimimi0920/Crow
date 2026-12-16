"""Reproduce the legacy and refilled models, then test paired bargaining reports."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_bargain import (
    ACQUIRED,
    MANIFEST,
    MANIFEST_SHA,
    contrast,
    records,
    replay,
)
from .city_resale_modelclash import stress
from .city_resale_signrefill import CITY, histories, sources
from .city_resale_weakclock import replay as restore
from .run_city_local_cashflow import SOURCE, SZ
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_weakclock import PARENT as REFILL

PARENT = "city-resale-weakclock-20261215-v1.json"
PARENT_SHA = "5119a30fb816746f8d7618c85658789a8012e1f4c3e57772875f287ab1e39cf4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BARGAIN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f91f8ea106c78540882712c6d98bd9dd7fa04aff46ccb62aa6765bcd004e7cbe"
PAIRS = tuple(a + "-F" for a in "SVDCHAT") + ("R-K", "S-K", "S-N", "F-K", "F-N", "K-N")


def evaluate(rows, prior, ledger):
    out = {"ledger": ledger, "contrast": contrast(ledger)}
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
    gates["controls"] = all(s["net"] > z["pairs"][k + "-F"]["net"] for k in "VD")
    return {**out, "gates": gates}


def baselines(doc, proxy, markets, books):
    old = history(doc)[0]
    new = {**old, CITY: histories(old[CITY], sources())["S"]}

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    raw = {CITY: read(SOURCE.name)["sources"][CITY], "深圳": read(SZ.name)["sources"]}
    loans = {k: {v["observation_month"]: v for v in rs} for k, rs in raw.items()}
    if any(len(loans[k]) != len(rs) for k, rs in raw.items()):
        raise ValueError("duplicate loan month")
    previous = read(REFILL)["publication_proxy"]
    for stage, key, rows, cal, peers in panels(doc, proxy, markets, books):
        ref = doc["publication_proxy"][stage]["results"][key]
        seq, ledger = restore(
            rows, peers, cal, old, new, loans, previous[stage]["results"][key]["ledger"]
        )
        if ledger != ref["ledger"]:
            raise ValueError("different F calls")
        yield stage, key, rows, seq, ref


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: MANIFEST_SHA})
    groups = records()
    results = {}
    for stage, key, rows, restored, prior in baselines(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(ACQUIRED, doc["news_available_at"])[:10]:
            raise ValueError("review retrieval overlap")
        seq, ledger = replay(rows, restored, groups)
        z = evaluate(seq, prior, ledger)
        group = results.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][key] = z
        if key in ("primary", "joint"):
            if [r["origin"] for r in ledger] != sorted(groups):
                raise ValueError("missing matched months")
            group["checks"][key] = all(z["gates"].values())
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bargain")
    out.update(news_available_at=ACQUIRED, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
