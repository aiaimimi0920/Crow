"""Replay a locked household-credit experiment. No live forecasts are emitted."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_loanpair as model
from .city_fold_harness import run
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-cashpeer-20261215-v1.json"
PARENT_SHA = "74a503735446f75748e55010d7ae7aa48bc8f165599be7ed7992e821f35a2222"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOANPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "85f605abc2877047d040e3059c36de7edc9ddfc0cf6b01410ad54bb6f2d0f303"
EXTRACTED = "2026-12-16T00:11:16.010952+08:00"


def check(z, prior, rows):
    ok = True
    for tag in ("all", "recent"):
        x, y = (z[tag]["scores"][a] for a in "PA")
        if y != prior[tag]["scores"]["A"]:
            raise ValueError("unmatched CASHPEER")
        ok &= (
            x["directional_n"] == y["directional_n"]
            and x["hits"] >= y["hits"]
            and x["mae_pp"] <= y["mae_pp"]
        )
    for a in "PBCD":
        extra = model.stats(rows, a)
        cur, old = (z["all"]["scores"][arm] for arm in (a, "A"))
        if (
            cur["hits"] - old["hits"] != extra["net"]
            or abs(cur["mae_pp"] - old["mae_pp"] - extra["delta"] / z["all"]["n"])
            > 1e-10
        ):
            raise ValueError("increment mismatch")
    return ok


def replicated(arms):
    return min(arms[k] for k in ("net", "adverse", "spaced")) > 0 and arms["delta"] <= 0


def evaluate(g, lag, cal, prices, books):
    tape = model.replay(g["windows"], cal, prices, books, lag)
    out = {
        "windows": tape,
        "groups": g["groups"],
        "results": {},
        "audit": model.audit(tape[19:], cal),
        "checks": {},
        "pressure_only": {},
    }
    audit = out["audit"]
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = out["results"][k] = report(seq, members, prior)
        ok = check(z, prior, [r for r in audit["ledger"] if r["city"] in members])
        if k in REQUIRED:
            pressure = out["pressure_only"][k] = passes(z, "P")
            out["checks"][k] = pressure and ok
    out["checks"]["transfer"] = all(
        replicated(audit["cities"][k]["arms"]["P"]) for k in model.TOWNS
    )
    out["checks"]["independent"] = False
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, model.OUTPUT: model.DIGEST})
    path = "scripts/analysis/city_resale_loanpair_source.py"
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_loanpair"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True, independent_city_verified=False, loanpair_available_at=EXTRACTED
    )
    return final


if __name__ == "__main__":
    run(build)
