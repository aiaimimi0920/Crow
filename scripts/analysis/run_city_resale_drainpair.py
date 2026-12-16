"""Replay paired absorption and volume independently on monthly and weekly evidence."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_drainpair as model
from .city_fold_harness import run
from .city_resale_drainpair_source import PROTOCOL, PROTOCOL_SHA
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loanlocal-20261216-v1.json"
PARENT_SHA = "3ba83f8dd92817c8e3365970693b1b621c9bb77ca5da87357d709be4cebe23e9"


def check(z, prior, audit):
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
        extra = audit[a]
        cur, old = (z["all"]["scores"][arm] for arm in (a, "A"))
        if (
            cur["hits"] - old["hits"] != extra["net"]
            or abs(cur["mae_pp"] - old["mae_pp"] - extra["delta"] / z["all"]["n"])
            > 1e-10
        ):
            raise ValueError("unmatched demand increment")
    return ok


def replicated(audit):
    return (
        min(
            audit["P"][k]
            for k in ("net", "without_pair", "without_discovery", "spaced", "adverse")
        )
        > 0
        and audit["P"]["delta"] <= 0
        and audit["D"]["net"] > 0
        and audit["D"]["delta"] <= 0
    )


def evaluate(g, lag, cal, monthly, weekly):
    tape = model.replay(g["windows"], cal, lag, monthly, weekly)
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
        audit = out["audit"][k] = model.audit(seq, members, cal)
        ok = check(z, prior, audit)
        if k in REQUIRED:
            pressure = out["pressure_only"][k] = passes(z, "P")
            out["checks"][k] = pressure and ok
    rows = out["audit"]["joint"]["ledger"] + out["audit"]["market16"]["ledger"]
    total = out["combined"] = {a: model.summarize(rows, a) for a in "PBCD"}
    out["checks"]["transfer"] = replicated(total)
    out["checks"]["independent"] = False
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, model.OUTPUT: model.DIGEST})
    path = "scripts/analysis/city_resale_drainpair_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    month, stamp = model.monthly(doc, books)
    week = model.weekly(doc)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if stamp[:10] <= max(w["issued_on"] for w in g["windows"]):
            raise ValueError("unexpected retrieval clock")
        results[s] = evaluate(g, {"initial": 2, "revision": 1}[s], cal, month, week)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_drainpair"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True, independent_city_verified=False, drainpair_available_at=stamp
    )
    return final


if __name__ == "__main__":
    run(build)
