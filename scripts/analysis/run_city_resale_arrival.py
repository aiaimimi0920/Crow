"""Replay weekly activity using only reports between consecutive issue days."""

from . import city_resale_arrival as model
from . import city_resale_originclock as scoring
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_stockdrain import weekly_inputs
from .run_city_resale_stockyear import inputs
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathfork-20261216-v1.json"
PARENT_SHA = "6ab95e8b19abeceb2c8b5b12a1764385dfec762d30b956b982927a3ec6dd0a7f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ARRIVAL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "2a414eedd093ca10396631f015777fe808c235b0eff4d93ba90f37431283153a"


def score(g, tape, cal):
    z = evaluate(g, tape, cal, scoring)
    z["rows"] = {w["origin"]: w["rows"] for w in tape if w["rows"]}
    z["signal"] = {}
    for key in ("primary", "other48", "market16"):
        q = z["audit"][key]
        p = q["strict"]["P"]
        gain = sum(
            r["net"] for r in q["ledger"] if r["city"] != "北京" and "P" in r["actions"]
        )
        z["signal"][key] = {"no_beijing": gain}
        ok = (
            gain > 0
            and p["delta"] <= 0
            and min(p[x] for x in ("net", "adverse", "spaced", "drop_year")) > 0
        )
        for tag in ("all", "recent"):
            v = z["results"][key][tag]["scores"]
            ok &= (
                v["P"]["hits"] > v["A"]["hits"] and v["P"]["mae_pp"] <= v["A"]["mae_pp"]
            )
        z["checks"][key] = z["checks"].get(key, True) and ok
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    editions, _ = inputs(doc)
    weekly, stamp = weekly_inputs(doc)
    groups = panel["initial"]["groups"]
    reports = model.prepare(editions, weekly, set(groups["joint"] + groups["market16"]))
    first = min(r["retrieved"] for r in editions)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review actual retrieval")
        tape = model.replay(panel, stage, cal, reports)
        z = results[stage] = score(g, tape, cal)
        z["mixed"] = [w["origin"] for w in tape if w["mixed"]]
        for k, v in z["signal"].items():
            v.update(model.audit(tape, g["groups"][k]))
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_arrival")
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_volume_pdf=first,
        weekly_available_at=stamp,
        reports=reports,
    )
    return out


if __name__ == "__main__":
    run(build)
