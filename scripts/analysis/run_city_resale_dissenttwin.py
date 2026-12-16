"""Compact same-city counterfactual. No replacement forecasts are published."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_dissenttwin as model
from .city_fold_harness import run
from .city_resale_tailout import period
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dissentrank-20261216-v1.json"
PARENT_SHA = "b55e038325c553f7f127937c836085bf786971ced07892676806c167bc6d07ec"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DISSENTTWIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "41ddd3d3c9590bc2ac122b1bdcc06c8545b1274adb1f2b652c78e03f2461158f"
TWIN = "city-resale-votetwin-20261215-v1.json"
AGE = "city-resale-dissentage-20261216-v1.json"


def comparison(tape, primary):
    seq = tape if primary else tape[19:]
    return [w for w in seq if period(w["origin"]) != "overlap"]


def evaluate(g, twin, original, lag, cal):
    tape = model.replay(g, twin, lag, cal)
    groups = g["groups"]
    stats = {}
    for key, members in groups.items():
        seq = tape if key == "primary" else tape[19:]
        stats[key] = {}
        for tag, rows in (
            ("all", seq),
            ("recent", seq[-70:]),
            ("clean", comparison(tape, key == "primary")),
        ):
            z = stats[key][tag] = model.summarize(rows, members)
            prior = (
                original["audit"][key]["clean"]
                if tag == "clean"
                else original["results"][key][tag]
            )
            if (
                z["A"]["adjusted"] != prior["scores"]["B"]
                or z["A"]["base"] != prior["scores"]["A"]
            ):
                raise ValueError("different original actions")
            if (
                tag != "clean"
                and z["T"]["base"] != twin["results"][key][tag]["scores"]["T"]
            ):
                raise ValueError("different simple model")
    return {
        "groups": groups,
        "results": stats,
        "month_gap": model.gap(comparison(tape, False), groups),
        "checks": {"diagnostic_only": False},
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    twin, age = [
        json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))["publication_proxy"]
        for f in (TWIN, AGE)
    ]
    results = {
        s: evaluate(doc["publication_proxy"][s], twin[s], age[s], lag, cal)
        for s, lag in (("initial", 2), ("revision", 1))
    }
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dissenttwin"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
