"""Compare historical unexpected new-home moves with the unchanged A calls."""

from . import city_resale_originclock as scoring
from . import city_resale_pathshock as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathsize-20261216-v1.json"
PARENT_SHA = "214e82eba3b0e1c49ab5911d710ed3f0c5d88ef6301cc2d9d83d16b7562b10ec"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHSHOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f8ea9c482a5c263e46cb7e687a6db2df6adffa97c6994789efdfa57dc2be5488"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    new = [book for _, book in calendars(doc, books)]
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, new, 2 if stage == "initial" else 1)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["rows"] = {w["origin"]: w["rows"] for w in tape if w["rows"]}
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
                v["bounds"] is not None and v["bounds"][0] > 0
                for v in t["target"]["interval"].values()
            )
            for tag in ("all", "recent"):
                v = z["results"][key][tag]["scores"]
                ok &= (
                    v["P"]["hits"] > v["A"]["hits"]
                    and v["P"]["mae_pp"] <= v["A"]["mae_pp"]
                )
            z["checks"][key] = z["checks"].get(key, True) and ok
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathshock"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
