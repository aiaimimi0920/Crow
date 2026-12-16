"""Evaluate the locked cash-shift rule against its pre-transfer predictions."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_cashgeo as model
from .city_fold_harness import run
from .city_resale_firmflow import combined
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-cashplace-20261215-v2.json"
PARENT_SHA = "ecdf930c3ce3c6eebd3b0e909b0a05c2f08826a0f279fa6c845e8379c3655be1"
BASE = "city-resale-cashshift-20261215-v2.json"
BASE_SHA = "2f648920d04636005c052967dc7c5cd661aaa8953d06846750421737042be658"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CASHGEO_PROTOCOL_20261215.md"
PROTOCOL_SHA = "4933cad3cbee0cc527234eb0d4df05cfaa6032def9067628c1255bcc5df80f48"
EXTRACTED = "2026-12-15T23:48:38.367272+08:00"


def check(z, prior, audit):
    extra = audit["P-A"]
    full = z["all"]
    for tag in ("all", "recent"):
        if z[tag]["scores"]["A"] != prior[tag]["scores"]["P"]:
            raise ValueError("unmatched CASHSHIFT")
    for a, b, key in (
        ("P", "A", "P-A"),
        ("B", "J", "B"),
        ("C", "J", "C"),
        ("D", "J", "D"),
    ):
        x, y = full["scores"][a], full["scores"][b]
        if (
            x["hits"] - y["hits"] != audit[key]["net"]
            or abs(x["mae_pp"] - y["mae_pp"] - audit[key]["delta"] / full["n"]) > 1e-10
        ):
            raise ValueError("unmatched incremental ledger")
    for tag in ("all", "recent"):
        x, y = (z[tag]["scores"][a] for a in "PA")
        if (
            x["directional_n"] != y["directional_n"]
            or x["hits"] < y["hits"]
            or x["mae_pp"] > y["mae_pp"]
        ):
            return False
    return min(
        extra[k] for k in ("net", "adverse", "drop", "drop_one", "spaced")
    ) > 0 and audit["B"]["net"] > max(audit[a]["net"] for a in "CD")


def evaluate(g, lag, cal, prices, books):
    tape = model.replay(g["windows"], cal, prices, books, lag)
    out = {
        "windows": tape,
        "groups": g["groups"],
        "results": {},
        "audit": {},
        "checks": {},
        "pressure_only": {},
    }
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = out["results"][k] = report(seq, members, prior)
        stats = out["audit"][k] = model.audit(seq, members, cal)
        ok = check(z, prior, stats)
        if k in REQUIRED:
            pressure = out["pressure_only"][k] = passes(z, "P")
            out["checks"][k] = pressure and ok
    if out["audit"]["primary"]["ledger"]:
        raise ValueError("unexpected primary action")
    rows = out["audit"]["joint"]["ledger"] + out["audit"]["market16"]["ledger"]
    out["regions"] = {p: model.regional(tape[19:], p, rows) for p in books}
    out["checks"]["independent"] = False
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, model.OUTPUT: model.DIGEST})
    path = "scripts/analysis/city_resale_cashgeo_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    if doc["inputs"][BASE] != BASE_SHA:
        raise ValueError("unexpected pre-placebo parent")
    original = json.loads(_verified(OUTPUT_ROOT / BASE, BASE_SHA))["publication_proxy"]
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    reports = model.load()
    times = [r["taken"] for b in reports.values() for r in b.values()]
    results: dict[str, dict] = {}
    for s, g in original.items():
        if max(times) > EXTRACTED or min(times)[:10] <= max(
            w["issued_on"] for w in g["windows"]
        ):
            raise ValueError("unexpected actual origins")
        if g["groups"] != doc["publication_proxy"][s]["groups"]:
            raise ValueError("group mismatch")
        results[s] = evaluate(g, {"initial": 2, "revision": 1}[s], cal, prices, reports)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_cashgeo"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True,
        independent_city_verified=False,
        cashgeo_available_at=EXTRACTED,
        incremental_unique={
            k: combined(g["audit"][k]["ledger"] for g in results.values())
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
