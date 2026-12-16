"""Historical brokerage-equity news; actual receipt dates remain binding."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_broker as model
from .city_fold_harness import run
from .city_resale_broker_source import SHEET, calendar
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundcheck-20261216-v1.json"
PARENT_SHA = "84d84bb0dbd6d4fd59a4f43be8cd80153bd6719c69f901a2147d4c7dcec6224d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BROKER_PROTOCOL_20261216.md"
PROTOCOL_SHA = "343b6530bb1ed045b449b094f6395e38ed698b5b8e59a903af0c3f90c72d62e8"
DIGEST = "8628f1adbb51b6f5edc3b442923273c22605e64490bc9a172cc3b8c8a8b11a9a"


def study(g, cal, stage, data, days, delay):
    tape = model.replay(g, cal, 2 if stage == "initial" else 1, data, days, delay)
    z = score(g, tape, cal)
    z["geography"] = model.audit(tape, g["groups"])
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SHEET: DIGEST})
    code = "scripts/analysis/city_resale_broker_source.py"
    doc["code_sha256"][code] = sha256((ROOT / code).read_bytes()).hexdigest()
    data = json.loads(_verified(ROOT / SHEET, DIGEST))
    first = min(p["retrieved"] for a in data.values() for p in a["raw"].values())
    cal, _ = sources(doc, books)
    days = calendar()
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review real time coverage")
        z = results[stage] = study(g, cal, stage, data, days, 0)
        z["delay"] = study(g, cal, stage, data, days, 7)
        z["checks"]["new_period"] = False
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_broker")
    out.update(
        post_hoc=True, independent_city_verified=False, first_broker_retrieval=first
    )
    return out


if __name__ == "__main__":
    run(build)
