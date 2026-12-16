"""Replay the fixed enterprise screen and reconcile each change with LOADLEASE."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_firmflow as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-loadlease-20261215-v1.json"
PARENT_SHA = "e4a9543acdf87015894ea05145acd96ade61dd8249338aec960af19d202c809b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FIRMFLOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "aa9142f1a17d2f7c9b78370f30fe89062261f712d42d050c89a6de0b8aa548b4"
EXTRACTED = "2026-12-15T23:20:34.823117+08:00"


def check(z, prior, audit):
    extra = audit["P-A"]
    full = z["all"]
    for tag in ("all", "recent"):
        if z[tag]["scores"]["A"] != prior[tag]["scores"]["P"]:
            raise ValueError("unmatched combination")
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
    return (
        min(
            extra[k]
            for k in ("net", "adverse", "drop", "outside_hb", "outside_2019", "spaced")
        )
        > 0
        and audit["B"]["net"] > audit["D"]["net"]
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, model.OUTPUT: model.DIGEST})
    path = "scripts/analysis/city_resale_firmflow_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    balances = model.balances()
    taken = [r["taken"] for b in balances.values() for r in b.values() if "e" in r]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if max(taken) > EXTRACTED or min(taken)[:10] <= max(
            w["issued_on"] for w in g["windows"]
        ):
            raise ValueError("unexpected retrieval clock")
        tape = model.replay(
            g["windows"], cal, prices, balances, {"initial": 2, "revision": 1}[s]
        )
        out = results[s] = {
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
            stats = out["audit"][k] = model.audit(model.ledger(seq, members, cal))
            ok = check(z, prior, stats)
            if k in REQUIRED:
                pressure = out["pressure_only"][k] = passes(z, "P")
                out["checks"][k] = pressure and ok
        out["checks"]["independent"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_firmflow"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True,
        independent_city_verified=False,
        firmflow_available_at=EXTRACTED,
        incremental_unique={
            k: model.combined(g["audit"][k]["ledger"] for g in results.values())
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
