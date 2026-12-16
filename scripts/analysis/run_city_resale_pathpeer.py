"""Test the incremental information of the new-home release in donor analogues."""

from . import city_resale_originclock as scoring
from . import city_resale_pathpeer as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathshock-20261216-v1.json"
PARENT_SHA = "5059f7e8649ece73dd262e7731609dd190dbacf7bdb758e77e0e201c31a1904c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHPEER_PROTOCOL_20261216.md"
PROTOCOL_SHA = "8e33072af58e1b73aa442beac85547f6ea01710e1f7875ce73e46ef187c0939b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(
            g,
            doc["publication_proxy"][stage]["rows"],
            cal,
            2 if stage == "initial" else 1,
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["rows"] = {w["origin"]: w["rows"] for w in tape if w["rows"]}
        z["end"] = [w["end"] for w in tape]
        z["signal"] = {}
        for key in ("primary", "other48", "market16"):
            t = z["signal"][key] = model.audit(tape, g["groups"][key], cal)
            q = z["audit"][key]
            t["no_beijing"] = sum(
                r["net"]
                for r in q["ledger"]
                if r["city"] != "北京" and "P" in r["actions"]
            )
            p = q["strict"]["P"]
            ok = (
                t["no_beijing"] > 0
                and p["delta"] <= 0
                and min(p[x] for x in ("net", "adverse", "spaced", "drop_year")) > 0
            )
            ok &= all(
                v["gain"] is not None and v["gain"] > 0 for v in t["controls"].values()
            )
            for tag in ("all", "recent"):
                v = z["results"][key][tag]["scores"]
                ok &= (
                    v["P"]["hits"] > v["A"]["hits"]
                    and v["P"]["mae_pp"] <= v["A"]["mae_pp"]
                )
            z["checks"][key] = z["checks"].get(key, True) and ok
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathpeer"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
