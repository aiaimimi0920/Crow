"""Replay both price cutoffs and test a price-deceleration filter."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_signedrelease import SIGNING
from .city_resale_signrefill import CITY, histories, sources
from .city_resale_weakclock import ARMS, replay
from .city_reversal_metrics import paired
from .run_city_local_cashflow import SOURCE, SZ
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-signrefill-20261215-v1.json"
PARENT_SHA = "de3591ee8fb0657b06707ca3777cd69b46f58f8eb7679905ec75cee3c777044f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WEAKCLOCK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "7361b5dac1f3e6a6eee180c25da865eb27d3164321778d002a496ac30ff68391"
PAIRS = tuple(a + "-F" for a in ARMS if a != "F") + (
    "S-K",
    "S-N",
    "F-K",
    "F-N",
    "K-N",
    "T-K",
)


def evaluate(rows, prior, ledger):
    out = {"ledger": ledger}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(
            z["scores"][k] != prior[tag]["scores"]["S" if k == "F" else k]
            for k in "FKN"
        ) or any(z["pairs"]["F-" + k] != prior[tag]["pairs"]["S-" + k] for k in "KN"):
            raise ValueError("different controls")
        gates[tag] = all(
            z["pairs"]["S-" + k]["net"] > 0
            and z["pairs"]["S-" + k]["mae_delta_pp"] <= 0
            for k in "FKN"
        )
        out[tag] = z
    z = out["all"]
    out["stress"] = stress(rows, "S", "F")
    cells = [
        c
        for w in rows
        if w["origin"][:7] not in ("2024-09", "2024-10") and w["origin"] < "2025-12"
        for c in w["cities"].values()
    ]
    out["omit_both"] = paired(cells, "S", "F")
    gates["stress"] = min(out["stress"]["spaced"], out["omit_both"]["net"]) > 0
    gates["intervals"] = all(
        v["S-F"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
    )
    gates["controls"] = all(
        z["pairs"]["S-F"]["net"] > z["pairs"][k + "-F"]["net"] for k in "DL"
    )
    if all(k in z["by_city"] for k in SIGNING):
        gates["transfer"] = all(z["by_city"][k]["S-F"]["net"] > 0 for k in SIGNING)
    return {**out, "gates": gates}


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    old = history(doc)[0]
    new = {**old, CITY: histories(old[CITY], sources())["S"]}

    def read(f):
        return json.loads(_verified(OUTPUT_ROOT / f.name, doc["inputs"][f.name]))[
            "sources"
        ]

    raw = {CITY: read(SOURCE)[CITY], "深圳": read(SZ)}
    loans = {k: {v["observation_month"]: v for v in rs} for k, rs in raw.items()}
    if any(len(loans[k]) != len(rs) for k, rs in raw.items()):
        raise ValueError("duplicate loan month")
    results = {}
    for stage, key, rows, cal, peers in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= doc["news_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        ref = doc["publication_proxy"][stage]["results"][key]
        seq, ledger = replay(rows, peers, cal, old, new, loans, ref["ledger"])
        z = evaluate(seq, ref, ledger)
        group = results.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][key] = z
        if key in ("primary", "joint"):
            group["checks"][key] = all(z["gates"].values())
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_weakclock"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
