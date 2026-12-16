"""Evaluate price alerts confirmed by distinct vintages of local resale volume."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_originclock as scoring
from . import city_resale_pathvolume as model
from . import run_city_resale_monthly as monthly
from . import run_city_resale_pulse as weekly
from .city_fold_harness import run
from .city_resale_pulse import select
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathrank import NAMES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathlocal-20261216-v1.json"
PARENT_SHA = "38fbe8872c18157f9220ba79e0ad3dea89ab9d32098c0503177c8839f03622f1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHVOLUME_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4749d43c3bacaa6ad9e9ab403b89b5e4e6b5a262e50ca41da63895e35b56b89a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    if tuple(doc["score_order"]) != NAMES:
        raise ValueError("different risk scores")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    w, m = [
        json.loads(_verified(ROOT / mod.SOURCE, mod.SOURCE_SHA))
        for mod in (weekly, monthly)
    ]
    first = min(
        r["pdf"][0]
        for source in (w, m)
        for r in source["reports"]
        if r["status"] != "late_link"
    )
    early = select(w)
    late, _ = monthly.parse(m["reports"], cities)
    results = {}
    for stage, g in panel.items():
        if max(x["issued_on"] for x in g["windows"]) >= first[:10]:
            raise ValueError("review actual retrieval")
        local = doc["publication_proxy"][stage]["forecasts"]
        tape = model.replay(g, local, early, late)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["tables"] = [dict(t["table"], origin=t["origin"]) for t in tape]
        groups = dict(
            g["groups"],
            beijing=["北京"],
            rest=[k for k in g["groups"]["joint"] if k != "北京"],
        )
        z["confirmation"] = {
            k: {kind: model.audit(tape, keys, kind) for kind in ("weekly", "monthly")}
            for k, keys in groups.items()
        }
        for k in REQUIRED:
            item = z["audit"][k]
            for p in (item["P"], item["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
            for split in z["confirmation"][k].values():
                z["checks"][k] &= split["arms"]["P"]["net"] > max(0, split["expected"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathvolume"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(
        independent_city_verified=False, post_hoc=True, earliest_volume_pdf=first
    )
    return out


if __name__ == "__main__":
    run(build)
