"""Check the transfer frontier without changing the prior stock of forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_edgefront as model
from .city_fold_harness import run
from .city_resale_dissenttwin import replay as paired
from .run_city_regime import _verified
from .run_city_resale_dissenttwin import PARENT as PANEL
from .run_city_resale_dissenttwin import TWIN
from .run_city_resale_edgecast import evaluate
from .run_city_resale_flatfill import sources
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-edgecast-20261216-v1.json"
PARENT_SHA = "a6ef57d60b726ac0ca3bde39f6be165853ac84e40498389e970aff252561c77b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EDGEFRONT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c4db6e7518cd2b0435a1c9aee552acaf6842d02be7496372565587a345331132"


def build():
    doc, proxy, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, twin = [
        json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))["publication_proxy"]
        for f in (PANEL, TWIN)
    ]
    results = {}
    for s, lag in (("initial", 2), ("revision", 1)):
        prior = doc["publication_proxy"][s]
        g = panel[s]
        pairs = paired(g, twin[s], lag, cal)
        tape = model.replay(g, pairs, proxy, s, cal)
        z = results[s] = evaluate(g, tape, cal)
        z["eligible"] = {
            k: model.opportunities(tape[19:], g["groups"][k])
            for k in ("primary", "other48", "market16")
        }
        reasons = z["q_path"] = model.reasons(g, cal, prior["path"]["ledger"])
        if [sum(v[key] for v in reasons.values()) for key in ("n", "net")] != prior[
            "path"
        ]["last"]["Q"]:
            raise ValueError("unmatched last changes")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_edgefront"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        post_hoc_ceiling=model.ceiling(results.values()),
    )
    return out


if __name__ == "__main__":
    run(build)
