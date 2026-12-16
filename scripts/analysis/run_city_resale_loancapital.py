"""Test the scope of provincial loan shocks against the fixed LOANPAIR A."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_loancapital as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-loanpair-20261216-v1.json"
PARENT_SHA = "371f80126e9109d0bdee6e8262acb9bb66a22619d5cd2c27b11183bf6764679e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOANCAPITAL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "5f85eac371ecef06b875e986fb0a1ab7e91fe6cb98edc364659ad812bc51d1b7"
EXTRACTED = "2026-12-16T00:18:09.961109+08:00"


def check(z, prior, rows):
    ok = True
    for tag in ("all", "recent"):
        x, y = (z[tag]["scores"][a] for a in "PA")
        if y != prior[tag]["scores"]["A"]:
            raise ValueError("unmatched A")
        ok &= (
            x["directional_n"] == y["directional_n"]
            and x["hits"] >= y["hits"]
            and x["mae_pp"] <= y["mae_pp"]
        )
    for a in "PBCD":
        extra = model.summarize(rows, a)
        cur, old = (z["all"]["scores"][arm] for arm in (a, "A"))
        if (
            cur["hits"] - old["hits"] != extra["net"]
            or abs(cur["mae_pp"] - old["mae_pp"] - extra["delta"] / z["all"]["n"])
            > 1e-10
        ):
            raise ValueError("unmatched maturity increment")
    return ok


def transfer(full, other):
    return (
        min(full[k] for k in ("net", "adverse", "spaced", "drop_best")) > 0
        and full["delta"] <= 0
        and other["net"] > 0
        and other["delta"] <= 0
    )


def evaluate(g, lag, cal, prices, books):
    tape = model.replay(g["windows"], cal, prices, books, lag)
    audit = model.audit(tape, cal)
    out = {
        "windows": tape,
        "groups": g["groups"],
        "results": {},
        "audit": audit,
        "checks": {},
        "pressure_only": {},
    }
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = out["results"][k] = report(seq, members, prior)
        ok = check(
            z,
            prior,
            [
                r
                for r in audit["ledger"]
                if r["city"] in members and r["origin"] >= seq[0]["origin"]
            ],
        )
        if k in REQUIRED:
            pressure = out["pressure_only"][k] = passes(z, "P")
            out["checks"][k] = pressure and ok
    out["checks"]["transfer"] = transfer(audit["all"]["P"], audit["zhejiang"]["P"])
    out["checks"]["independent"] = False
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, model.OUTPUT: model.DIGEST})
    path = "scripts/analysis/city_resale_loancapital_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    reports = model.load()
    times = [r["taken"] for b in reports.values() for r in b.values()]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if max(times) > EXTRACTED or min(times)[:10] <= max(
            w["issued_on"] for w in g["windows"]
        ):
            raise ValueError("unexpected retrieval clock")
        results[s] = evaluate(g, {"initial": 2, "revision": 1}[s], cal, prices, reports)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loancapital"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True,
        independent_city_verified=False,
        loancapital_available_at=EXTRACTED,
    )
    return final


if __name__ == "__main__":
    run(build)
