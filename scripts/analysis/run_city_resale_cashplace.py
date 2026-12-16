"""Keep the geographic placebo separate from the candidate score."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_cashplace as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_pathcert import summary
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-cashshift-20261215-v2.json"
PARENT_SHA = "2f648920d04636005c052967dc7c5cd661aaa8953d06846750421737042be658"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CASHPLACE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d90420a5223bf0cdddce5b8df224c5a140c1b051c15845e1ab4663e571bf6a8e"
BEIJING = "beijing-pbc-household-20261213-v1.json"


def evaluate(seq, members, prior, cal):
    subset = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    z = {"all": summary(subset), "recent": summary(subset[-70:])}
    for tag in z:
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NLJA"):
            raise ValueError("different comparison")
    stats = model.audit(seq, members, cal)
    f = z["all"]["scores"]
    for a, data in (("P", [stats["on"]]), ("D", [stats["on"], stats["off"]])):
        if (
            f[a]["hits"] - f["A"]["hits"] != sum(r["net"] for r in data)
            or abs(
                (f[a]["mae_pp"] - f["A"]["mae_pp"]) * z["all"]["n"]
                - sum(r["delta"] for r in data)
            )
            > 1e-8
        ):
            raise ValueError("placebo discrepancy")
    return z, stats


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    rows = json.loads(_verified(OUTPUT_ROOT / BEIJING, doc["inputs"][BEIJING]))[
        "sources"
    ]
    if len(rows) != 142:
        raise ValueError("different Beijing series")
    clocks = model.clocks(rows)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = model.replay(
            g["windows"], cal, prices, {"initial": 2, "revision": 1}[s], clocks
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "audit": {},
            "checks": {"independent": False},
            "beijing_upper": {
                key: sum(w["beijing_clock"][key] for w in tape) for key in clocks
            },
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            out["results"][k], out["audit"][k] = evaluate(
                seq, members, g["results"][k], cal
            )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_cashplace"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(post_hoc=True, independent_city_verified=False, placebo_only=True)
    return final


if __name__ == "__main__":
    run(build)
