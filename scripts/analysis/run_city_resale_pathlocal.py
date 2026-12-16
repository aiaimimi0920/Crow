"""Fit rolling price-path controls before checking any hindsight certificates."""

from . import city_resale_originclock as scoring
from . import city_resale_pathlocal as model
from .city_fold_harness import run
from .city_resale_pathbound import partition
from .city_resale_pathquota import folds
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathbound import FLOW, collect
from .run_city_resale_pathbound import PARENT as NEWS
from .run_city_resale_pathpart import contrast
from .run_city_resale_pathrank import NAMES, compare, forecast
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathbound-20261216-v1.json"
PARENT_SHA = "a504f3e58bee5314847f3377c6a90b3376672500f6095843e34a37382930445c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHLOCAL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "17e0a7b2e310b5499d9e5df84e0a499f0f072e741c144593626e5b1953548917"


def ceilings(seq, flow, news, keys, tape):
    rows = collect(seq, flow, news, keys)
    for r in rows:
        scores = tape[r["i"]]["cities"][r["city"]]["estimate"]["scores"]
        r.update({a.lower(): scores[a] for a in "BCDP"})
    return {
        prefix + a: partition(rows, prefix + a, ())
        for prefix in ("", "BFN")
        for a in "bcdp"
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    left, right = sizes(doc, books)
    if left.keys() != right.keys() or any(
        left[m].keys() & right[m].keys() for m in left
    ):
        raise ValueError("different size calendars")
    bands = {m: left[m] | right[m] for m in left}
    panel, news, flow = [read(doc, f) for f in (PANEL, NEWS, FLOW)]
    results = {}
    for stage, g in panel.items():
        old = news[stage]["forecasts"]
        tape = model.replay(panel, stage, cal, bands, folds(g["groups"]), old)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = [dict(forecast(w), fits=w["fits"]) for w in tape]
        for k in (*REQUIRED, "external"):
            item = z["audit"][k]
            keys = g["groups"][k]
            for tag, seq in (
                ("comparison", tape[19:]),
                ("recent_comparison", tape[-70:]),
            ):
                report = item[tag] = compare(seq, keys)
                report["contrast"] = {a: contrast(seq, keys, a) for a in "BCD"}
            item["oracle_only"] = ceilings(
                g["windows"], flow[stage]["forecasts"], old, keys, tape
            )
            if k in REQUIRED:
                for p in (item["P"], item["strict"]["P"]):
                    z["checks"][k] &= (
                        min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                        and p["delta"] <= 0
                    )
                z["checks"][k] &= all(
                    item[tag]["contrast"][a]["mean"] > 0
                    for tag in ("comparison", "recent_comparison")
                    for a in "BCD"
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathlocal"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, score_order=NAMES)
    return out


if __name__ == "__main__":
    run(build)
