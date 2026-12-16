"""Test same-origin pairs among bearish calls, without selecting on actual turns."""

from . import city_resale_bearpair as model
from . import city_resale_bearpair_metrics as metrics
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ninescope-20261216-v1.json"
PARENT_SHA = "015f8f2d4b0944896ced5f3fc2d64e6c670fe9de543191577f96791d865e45e9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a92c9580b7b482edc9cc40f5f9d0545560833630c211c56e76f14168d8a83add"


def build():
    from hashlib import sha256

    from src.analysis.six_month.__main__ import ROOT

    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    key = "scripts/analysis/city_resale_bearpair_metrics.py"
    doc["code_sha256"][key] = sha256((ROOT / key).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, stage)
        z = results[stage] = score(g, tape, cal)
        z["models"] = {
            w["origin"]: {"last": w["last"], "fits": w["fits"]}
            for w in tape
            if w["last"]
        }
        for k, q in z["signal"].items():
            q["rank"] = metrics.audit(
                tape if k == "primary" else tape[19:], g["groups"][k]
            )
            z["checks"]["rank_" + k] = metrics.passes(q["rank"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearpair"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
