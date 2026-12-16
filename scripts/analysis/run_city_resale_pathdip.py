"""Do low-volume rebounds transfer beyond a known month and city?"""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_originclock as scoring
from . import city_resale_pathdip as model
from . import run_city_resale_monthly as monthly
from . import run_city_resale_pulse as weekly
from .city_fold_harness import run
from .city_resale_pulse import select
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathvolume-20261216-v1.json"
PARENT_SHA = "4ccf97f0911949578af3518e6a4bdba2ee78d72765270cf53240c26d9359ec8a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHDIP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c5aca57e4bec1d10e72cf958bf4e7cdc8408a2a7c42ba8b424ca50773edb7550"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    early = select(json.loads(_verified(ROOT / weekly.SOURCE, weekly.SOURCE_SHA)))
    raw = json.loads(_verified(ROOT / monthly.SOURCE, monthly.SOURCE_SHA))
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    late, _ = monthly.parse(raw["reports"], cities)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= doc["earliest_volume_pdf"][:10]:
            raise ValueError("review actual retrieval")
        tape = model.replay(g, doc["publication_proxy"][stage]["tables"], early, late)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["dips"] = {w["origin"]: w["dip"] for w in tape if w["dip"]}
        all_cities = g["groups"]["joint"] + g["groups"]["market16"]
        z["selection"] = {
            k: {s: model.summarize(tape, keys, s) for s in ("weekly", "monthly")}
            for k, keys in {**g["groups"], "combined": all_cities}.items()
        }
        for k in REQUIRED:
            for p in (z["audit"][k]["P"], z["audit"][k]["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
            for part in z["selection"][k].values():
                gain = part["arms"]["P"]["drop_month"]
                z["checks"][k] &= gain is not None and gain > 0
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathdip")
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_volume_pdf=doc["earliest_volume_pdf"],
    )
    return out


if __name__ == "__main__":
    run(build)
