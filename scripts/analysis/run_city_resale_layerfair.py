"""Diagnose the concentration of recent gains using four downstream switches."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_layerfair import compare, evaluate, replay
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_lowecho import baselines
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-basketgap-20261215-v1.json"
PARENT_SHA = "602fb07f55d6815313f162c152ddf7b87518bbb700769dae836b80dcbd8b511b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LAYERFAIR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "a8e51825d4287b06bb83da4553efbb470a423c1330c8710808e35f03e19a21d0"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    events = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))
    panels: dict[str, dict] = {}
    for s, key, seq, _ in baselines(doc, proxy, markets, books):
        if key in ("joint", "market52", "market16"):
            panels.setdefault(s, {})[key] = seq
    pairs = calendars(doc, books)
    original = doc["publication_proxy"]
    results = {}
    for s, g in original.items():
        local = events["publication_proxy"][s]["results"]
        tape = replay(g, panels[s], local, pairs)
        results[s] = evaluate(g, tape)
    final = receipt(
        doc, original, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_layerfair"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        diagnostic_only=True,
        passed=False,
        independent_city_verified=False,
        attribution=results,
        comparison=compare(original["initial"]["groups"], results),
    )
    return final


if __name__ == "__main__":
    run(build)
