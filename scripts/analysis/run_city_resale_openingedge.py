"""Last available day and median identification bands; no revision backfill."""

import json
from fractions import Fraction

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_openingedge as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_opening import DATA, DATA_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-opening-20261216-v1.json"
PARENT_SHA = "38cfd99a4b34098c3b9b4ce2deeabe78ec170909e6c203487b01d764d60f038f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OPENINGEDGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e53f267f3a5051b8feb6b8fa18b226d49495c200959928cb6d86d28ae13de919"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    book = json.loads(_verified(ROOT / DATA, DATA_SHA))
    cal, _ = sources(doc, books)
    results, seq = {}, {}
    for stage, g in read(doc, PANEL).items():
        tape, donors, series, changes = model.replay(
            g,
            cal,
            {"initial": 2, "revision": 1}[stage],
            book,
            doc["publication_proxy"][stage],
        )
        seq[stage] = tape
        z = results[stage] = score(g, tape, cal)
        z["policy"] = series
        z["changes"] = changes
        z["control"] = {w["origin"]: w["control"] for w in tape if w["control"]}
        z["edge"] = {}
        for name in (*z["signal"], "peers"):
            control = name == "peers"
            keys = donors if control else set(g["groups"][name]) - donors
            q = z["edge"][name] = model.audit(tape, keys, cal, control)
            r = q["parts"]["all"]
            ok = r["P"]["net"] > max(r[a]["net"] for a in "BCD") and r["P"][
                "delta"
            ] <= min(r[a]["delta"] for a in "BCD")
            ok &= r["P"]["delta"] <= 0 and Fraction(q["pooled"]["P"]["no_beijing"]) > 0
            ok &= min(q["excluded"][k] for k in ("net", "adverse")) > 0
            z["checks"]["extra_" + name] = ok
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_openingedge"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_policy_retrieval=doc["earliest_policy_retrieval"],
        changes=model.revisions(book),
        paired=model.paired(seq["initial"], seq["revision"]),
    )
    return out


if __name__ == "__main__":
    run(build)
