"""Paired test of a sustained regional warning conditional on city prices."""

from . import city_resale_cashshift as model
from .city_fold_harness import run
from .city_resale_firmflow import balances, combined
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-firmflow-20261215-v2.json"
PARENT_SHA = "c9c009261e9a8ff69f8f1d7a35b1c7d2eb185f1fa383ea0410b9da389a74bd2b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CASHSHIFT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b4ff85ee38d8926f9679f3ab362dbd2ab6b49136db4ddd736bc36aca870e8358"


def check(z, prior, audit):
    extra = audit["P-A"]
    full = z["all"]
    for tag in ("all", "recent"):
        if z[tag]["scores"]["A"] != prior[tag]["scores"]["A"]:
            raise ValueError("unmatched LOADLEASE")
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
        extra[k]
        for k in (
            "net",
            "adverse",
            "drop",
            "outside_hb",
            "outside_hn",
            "outside_2019",
            "spaced",
        )
    ) > 0 and audit["B"]["net"] > max(audit[a]["net"] for a in "CD")


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    reports = balances()
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = model.replay(
            g["windows"], cal, prices, reports, {"initial": 2, "revision": 1}[s]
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
            stats = out["audit"][k] = model.audit(seq, members, cal)
            ok = check(z, prior, stats)
            if k in REQUIRED:
                pressure = out["pressure_only"][k] = passes(z, "P")
                out["checks"][k] = pressure and ok
        out["checks"]["independent"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_cashshift"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True,
        independent_city_verified=False,
        incremental_unique={
            k: combined(g["audit"][k]["ledger"] for g in results.values())
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
