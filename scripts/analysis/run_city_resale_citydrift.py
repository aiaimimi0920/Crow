"""Test transferable city bias without selecting by historical call direction."""

from . import city_resale_citydrift as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_bankphase import PARENT as FREE
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankphase-20261216-v1.json"
PARENT_SHA = "868300aef3fde4f9bde4fe17995a65d366e53d03e6fc6d823af8ed4865e2b5f6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CITYDRIFT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "6542fb0453ff903c6a967c1fa18ef7ac2c259456f44c101ad3f31cfcca30199e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    free = read(doc, FREE)
    for stage, g in read(doc, PANEL).items():
        tape, donors, eligible = model.replay(
            g, cal, {"initial": 2, "revision": 1}[stage]
        )
        z = results[stage] = score(g, tape, cal)
        full = [w for w in tape if w["rows"]]
        z["blocks"] = {w["origin"]: w["blocks"] for w in full}
        slices = {
            "all": full,
            "2019": [w for w in full if w["origin"].startswith("2019")],
            "late": [w for w in full if w["origin"] >= "2022-01"],
        }
        for name, q in z["signal"].items():
            keys = sorted(set(eligible).intersection(g["groups"][name]))
            q["drift"] = {
                k: model.diagnostics(seq, keys, donors, free[stage]["rows"])
                for k, seq in slices.items()
            }
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_citydrift"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
