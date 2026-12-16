"""Frozen provincial series, explicitly limited to the public-day proxy."""

import json
from datetime import datetime
from fractions import Fraction
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_opening as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-firstdip-20261216-v1.json"
PARENT_SHA = "299119b0bd6786d4eb836e2a9f0615785e771d3c6dff52b009bae39b8c3f900c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OPENING_PROTOCOL_20261216.md"
PROTOCOL_SHA = "99c3e1a7376c68d228e36f55dbecb3ed7ae482893bb4a55a167458b1ab836a0e"
DATA = "docs/analysis/six-month/CITY_RESALE_OPENING_SOURCES_20261216.json"
DATA_SHA = "e79b2ab24c1a28abd545b4a915287b13bade0931150853f77f46ccd319991b87"
SOURCE = "scripts/analysis/city_resale_opening_source.py"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, DATA: DATA_SHA})
    doc["code_sha256"][SOURCE] = sha256((ROOT / SOURCE).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    book = json.loads(_verified(ROOT / DATA, DATA_SHA))
    first = min(datetime.fromisoformat(s["retrieved"]) for s in book.values())
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        if first.date().isoformat() <= max(w["issued_on"] for w in g["windows"]):
            raise ValueError("review retrieval clock")
        tape, donors, series = model.replay(
            g,
            cal,
            {"initial": 2, "revision": 1}[stage],
            book,
            doc["publication_proxy"][stage],
        )
        z = results[stage] = score(g, tape, cal)
        z["policy"] = series
        z["control"] = {w["origin"]: w["control"] for w in tape if w["control"]}
        z["opening"] = {}
        for name in (*z["signal"], "peers"):
            control = name == "peers"
            keys = donors if control else set(g["groups"][name]) - donors
            q = z["opening"][name] = model.audit(tape, keys, cal, control)
            r = q["parts"]["all"]
            ok = r["P"]["net"] > max(r[a]["net"] for a in "BCD") and r["P"][
                "delta"
            ] <= min(r[a]["delta"] for a in "BCD")
            ok &= r["P"]["delta"] <= 0 and Fraction(q["pooled"]["P"]["no_beijing"]) > 0
            z["checks"]["extra_" + name] = ok
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_opening")
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_policy_retrieval=first.isoformat(),
    )
    return out


if __name__ == "__main__":
    run(build)
