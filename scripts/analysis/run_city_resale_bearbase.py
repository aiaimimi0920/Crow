"""Cross-market exposure calibration of the immutable within-month pair ranks."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_bearbase as model
from . import city_resale_bearbase_metrics as metrics
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearpair-20261216-v1.json"
PARENT_SHA = "64a9b82efa38ac5d79bbeabfcb52ae96ce7b0d7ac288f477f7b8a0c158963ddb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARBASE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4263bf74e44fff21d62d76def6e420af00d1cf0bd0f67f62078b636e3e493530"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    key = "scripts/analysis/city_resale_bearbase_metrics.py"
    doc["code_sha256"][key] = sha256((ROOT / key).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        prior = doc["publication_proxy"][stage]
        tape = model.replay(g, cal, stage, prior)
        z = results[stage] = score(g, tape, cal)
        z["models"] = {w["origin"]: w["fits"] for w in tape if w["fits"]}
        for k, q in z["signal"].items():
            q["calibration"] = metrics.audit(
                tape if k == "primary" else tape[19:], g["groups"][k]
            )
            z["checks"]["calibration_" + k] = metrics.passes(q["calibration"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearbase"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
