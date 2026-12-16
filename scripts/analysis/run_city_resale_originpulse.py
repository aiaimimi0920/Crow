"""Check both vintages, preserving the original same-table control."""

from . import city_resale_originpulse as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import evaluate, inputs
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-origintrace-20261216-v1.json"
PARENT_SHA = "0597f63c80925670190116273c82f864de51f3c1e716b62f901f2732bf178a82"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ORIGINPULSE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "8ab72ab5d40673d6597d5fbdbb2548489da606861362f4f1bf493bfb987e9029"


def overlap(old, new):
    def select(rows, key, value):
        return {(r["origin"], r["city"]): r["net"] for r in rows if r[key] == value}

    u = select(old["ledger"], "last", "U")
    fund = select(new["ledger"], "kind", "fund")
    if any(u[k] != fund[k] for k in u.keys() & fund.keys()):
        raise ValueError("different same-table labels")
    return {
        tag: {"n": len(keys), "net": sum((u | fund)[k] for k in keys)}
        for tag, keys in (
            ("common", u.keys() & fund.keys()),
            ("u_only", u.keys() - fund.keys()),
            ("fund_only", fund.keys() - u.keys()),
        )
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    reports = supplies(doc)
    panel, indices, _ = inputs(doc)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(panel, cal, stage, indices, reports)
        z = results[stage] = evaluate(g, tape, cal, model)
        for k, audit in z["audit"].items():
            if stage == "initial":
                previous = doc["publication_proxy"][stage]["audit"][k]
                audit["overlap"] = overlap(previous, audit)
            if k in REQUIRED:
                p = audit["P"]
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_originpulse"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
