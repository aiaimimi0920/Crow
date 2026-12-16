"""Offline release-date sensitivity only. No replacement of published calls."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_gzshare as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-postrecord-20261216-v1.json"
PARENT_SHA = "35ac5721ebca31bf8a5c91179cb30260b560dfdc2676ddaad69c32fb8ce79af1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GZSHARE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "5197573d86f0f5089901d76713728ad0210c7a3bb7c6cbf65c972729e7942370"
SHEET = "docs/analysis/six-month/CITY_RESALE_GZSHARE_SOURCES_20261216.json"
SHEET_SHA = "19dc1f8c8ded687b37a173570651f002fc30d1ad743088363fe0a6e85da10752"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SHEET: SHEET_SHA})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports = json.loads(_verified(ROOT / SHEET, SHEET_SHA))
    stamp = min(r["retrieved"] for r in reports.values())
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review actual retrieval")
        for key, delay, loose in (
            ("primary", 0, False),
            ("delayed", 7, False),
            ("expanded", 0, True),
            ("expanded_delayed", 7, True),
        ):
            tape = model.replay(g, cal, stage, reports, delay, loose)
            q = score(g, tape, cal)
            model.diagnostics(q, g, cal, stage)
            if key == "primary":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z[key] = q
        z["checks"].update(
            new_period=False,
            confirmed_elsewhere=False,
            robust=z["share_audit"]["P"]["missing"]["net"][0] > 0
            and z["share_audit"]["P"]["pre_discovery"]["net"] > 0
            and z["delayed"]["audit"]["other48"]["P"]["net"] > 0
            and z["loss"]["other48"]["passed"],
        )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gzshare")
    out.update(post_hoc=True, independent_city_verified=False, gzshare_retrieved=stamp)
    return out


if __name__ == "__main__":
    run(build)
