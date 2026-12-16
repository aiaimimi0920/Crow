"""Separate feasible online calibration from an explicitly retrospective upper bound."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import error, hit
from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_halfbound import ARMS, ceiling, replay, rolling
from .city_resale_modelclash import stress
from .run_city_regime import _verified
from .run_city_resale_halfanchor import PARENT as FITS
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-halfanchor-20261215-v1.json"
PARENT_SHA = "73870217b8eb4d486094bb987e51d1dc5efba781aea4dcd49b75f321e87f4acf"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HALFBOUND_PROTOCOL_20261215.md"
PROTOCOL_SHA = "0b38fba4c7e9cb219c012803dd4672587c2d644c4565d4538773b8b71e616683"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N")


def audit(rows, parent):
    tape = []
    items = []
    for w in rows:
        for k, c in w["cities"].items():
            if c["line"] is None:
                continue
            tape.append([w["issued_on"], k, c["picks"]])
            items.append(
                (
                    c["line"],
                    int(hit(c, "R")) - int(hit(c, "K")),
                    error(c, "R") - error(c, "K"),
                )
            )
    for a, b in (("W", "S"), ("R", "R")):
        prior = {(r[0], r[2]) for r in parent["ledger"] if b in r[3]}
        if prior != {(t, k) for t, k, f in tape if a in f}:
            raise ValueError("different fixed-scale calls")
    return {
        "ledger": tape,
        "oracle_only": ceiling(items),
        "S-K": stress(rows, "S", "K"),
    }


def evaluate(rows, parent, key):
    out = {}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(
            z["scores"][a] != parent[tag]["scores"][b]
            for a, b in (("K", "K"), ("N", "N"), ("R", "R"), ("W", "S"))
        ):
            raise ValueError("changed controls")
        z["audit"] = audit(batch, parent[tag]["audit"])
        gates[tag] = all(
            z["pairs"][p]["net"] > 0 and z["pairs"][p]["mae_delta_pp"] <= 0
            for p in ("S-N", "S-K")
        )
        out[tag] = z
    z = out["all"]
    s = z["audit"]["S-K"]
    gates["stress"] = min(s["drop_two"], s["drop_city"], s["spaced"], *s["phases"]) > 0
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
    )
    if key == "joint":
        gates["controls"] = all(s["net"] > z["pairs"][a + "-K"]["net"] for a in "LZWR")
    return {**out, "gates": gates}


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    source = json.loads(_verified(OUTPUT_ROOT / FITS, doc["inputs"][FITS]))[
        "publication_proxy"
    ]
    results = {}
    main = {}
    for s, k, rows, cal, _ in panels(doc, proxy, markets, books):
        ids = (
            {
                city: g
                for g, q in proxy.items()
                for city in q[s]["windows"][-1]["cities"]
            }
            if k != "market16"
            else dict.fromkeys(rows[0]["cities"], "extra")
        )
        if k == "joint":
            results[s] = {
                "results": {},
                "checks": {},
                "scales": rolling(rows, ids, cal),
            }
        group = results[s]
        subset = main[s] if k in ("primary", "external") else None
        seq = replay(rows, cal, ids, source[s]["fits"], group["scales"], subset)
        if k == "joint":
            main[s] = {w["origin"]: w for w in seq}
        z = evaluate(seq, doc["publication_proxy"][s]["results"][k], k)
        group["results"][k] = z
        if k != "market52":
            group["checks"][k] = all(z["gates"].values())
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_halfbound"
    )


if __name__ == "__main__":
    run(build)
