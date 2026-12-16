"""Early backcast of a flat-print fill. Not a paired release candidate."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_prepanel as model
from .city_fold_harness import run
from .city_resale_era import GROUPS
from .run_city_regime import _verified
from .run_city_resale_era import inputs, verify
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-laggard-20261214-v1.json"
PARENT_SHA = "b611f98d166154e22ac975f5c776eb06cec403963447ca0ca09fe31b01e27929"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PREPANEL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b243c4036d46ea6d7a1987169ffa5c725a36586ed01355289fe89b8649ae54c7"
ERA = "city-resale-era-20261214-v1.json"
ERA_SHA = "65715e2f15c202faeeacfb32026250dba8dc538c58cb14a3d87d5bae4eb6816a"


def replay(cal, windows, extra, offset):
    rows = []
    for i, (w, old) in enumerate(zip(windows, extra, strict=True)):
        if w["origin"] != str(add_months(date(2011, 10, 12), i)):
            raise ValueError("different origin")
        local, calls, ticks = model.issue(cal, w, offset)
        cells, truth = model.outcome(cal, w, calls, ticks)
        for ref, group in ((w, "primary"), (old, "extra")):
            if set(ref["cities"]) != set(GROUPS[group]):
                raise ValueError("different cities")
            verify(ref, w, truth, local)
        rows.append(cells)
    if len(rows) != 19:
        raise ValueError("missing early month")
    groups = {
        key: {
            name: model.report(part, keys)
            for name, part in (("main", rows[:9]), ("bridge", rows[9:]), ("full", rows))
        }
        for key, keys in GROUPS.items()
    }
    return {
        "rows": rows,
        "groups": groups,
        "checks": {
            "early_extra": groups["extra"]["main"]["diagnostic"],
            "bridge_extra": groups["extra"]["bridge"]["diagnostic"],
            "transfer": groups["peers"]["main"]["diagnostic"],
            "unchanged_directional_coverage": groups["extra"]["full"]["fills"]["B"]["n"]
            == 0,
            "long_panel_available": len(rows) >= 156,
        },
    }


def build():
    doc, proxy, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(OUTPUT_ROOT / ERA, ERA_SHA))
    doc["inputs"][ERA] = ERA_SHA
    for name in ("city_resale_era", "run_city_resale_era"):
        key = f"scripts/analysis/{name}.py"
        digest = prior["code_sha256"][key]
        _verified(ROOT / key, digest)
        doc["code_sha256"][key] = digest
    cal, extra = inputs(doc, books)
    results = {
        s: replay(cal, proxy["primary"][s]["windows"][:19], extra[s]["windows"], offset)
        for s, offset in (("initial", 2), ("revision", 1))
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_prepanel"
    )


if __name__ == "__main__":
    run(build)
