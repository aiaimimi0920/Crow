"""Audit city selection with and without observed discovery months."""

from . import city_resale_originclock as scoring
from . import city_resale_pathfork as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pathpeer import PARENT as SHOCK
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathpeer-20261216-v1.json"
PARENT_SHA = "596c08186f5ba08fa7df5044b81703020ebca096ca36a12768ae1293dcfc10dd"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHFORK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "15d240ef701833068b871f5b7d220cd2f17ace60392fecd8def273caed0c3316"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    tapes = {}
    prior = read(doc, SHOCK)
    for stage, g in read(doc, PANEL).items():
        tape = tapes[stage] = model.replay(
            g, prior[stage]["rows"], cal, 2 if stage == "initial" else 1
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["rows"] = {w["origin"]: w["moves"] for w in tape if w["moves"]}
        z["signal"] = {}
        for key in model.GROUPS:
            t = z["signal"][key] = model.audit(tape, key)
            ref = doc["publication_proxy"][stage]["signal"][key]["target"]["all"]
            if t["counts"].get("split", 0) != ref["pairs"]:
                raise ValueError("different split pairs")
            p = z["audit"][key]["strict"]["P"]
            a = t["arms"]["P"]
            ok = (
                min(
                    a.get(k, 0) for k in ("no_beijing", "disjoint_net", "new_table_net")
                )
                > 0
            )
            ok &= (
                p["delta"] <= 0
                and min(p[x] for x in ("net", "adverse", "spaced", "drop_year")) > 0
            )
            for tag in ("all", "recent"):
                v = z["results"][key][tag]["scores"]
                ok &= (
                    v["P"]["hits"] > v["A"]["hits"]
                    and v["P"]["mae_pp"] <= v["A"]["mae_pp"]
                )
            z["checks"][key] = z["checks"].get(key, True) and ok
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathfork"
    )
    out["overlap"] = {
        k: model.overlap(tapes["initial"], tapes["revision"], k) for k in model.GROUPS
    }
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
