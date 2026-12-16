"""Restore both 52-city panels and isolate the effect of replacing voters' forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_votetwin import audit, replay, summary, timing
from .run_city_regime import _verified
from .run_city_resale_lowecho import baselines
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_votesize import passes, pressure

PARENT = "city-resale-votesize-20261215-v1.json"
PARENT_SHA = "1ac0e69523c780480eef5a876da11c8aebec77c1c8c131e097ffc62c116137a0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOTETWIN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "265920c2518a7023369f28b36ae5767e6842a015a134aa5ae66d7c77618d131c"
ANCHOR = "city-resale-shockproof-20261215-v2.json"


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P": pressure(seq, "P")},
    }
    z["stress"] = z["pressure"]["P"]
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different paired scores")
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    anchor = json.loads(_verified(OUTPUT_ROOT / ANCHOR, doc["inputs"][ANCHOR]))[
        "publication_proxy"
    ]
    simple = {}
    for s, k, rows, _ in baselines(doc, proxy, markets, books):
        if k not in ("market52", "joint", "market16"):
            continue
        audit(rows, anchor[s]["results"][k])
        if k == "market52":
            simple[s] = rows
        else:
            for w, v in zip(
                rows, doc["publication_proxy"][s]["windows"][19:], strict=True
            ):
                if w["origin"] != v["origin"] or any(
                    c["forecast_pct"][a] != v["cities"][city]["forecast_pct"][a]
                    for city, c in w["cities"].items()
                    for a in "NL"
                ):
                    raise ValueError("different original model")
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, simple[s])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "timing": timing(tape[19:], g["groups"]),
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_votetwin"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
