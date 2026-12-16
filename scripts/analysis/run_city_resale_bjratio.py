"""Measure whether a late-month change is unusual given prior reports."""

from . import city_resale_bjratio as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bjhalf-20261216-v1.json"
PARENT_SHA = "59c3eac10e998faffbeff2a96a1c10689b0031c3ea6a3397303fbef41937570e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BJRATIO_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1ba69dc953764233bf61e2212fe85cde9e6e5adc209869313759cd9f08bdb40a"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    views = model.baseline(doc["snapshots"], False)
    reduced = model.baseline(doc["snapshots"], True)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= doc["bjhalf_available_at"][:10]:
            raise ValueError("review raw retrieval")
        z = results[stage] = score(g, model.replay(g, views), cal)
        alt = z["original"] = score(g, model.replay(g, reduced), cal)
        known = doc["publication_proxy"][stage]["half"]["both_wrong"]
        for case in (z, alt):
            case["parts"] = model.pressure(case["audit"]["primary"]["ledger"], known)
        s = z["results"]["primary"]["all"]["scores"]
        q = alt["audit"]["primary"]["P"]
        z["checks"]["extra"] = (
            all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
            and all(
                z["parts"][k]["action"]["net"] > 0 for k in ("early", "late", "dated")
            )
            and q["net"] > 0
            and q["delta"] <= 0
        )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bjratio")
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        bjhalf_available_at=doc["bjhalf_available_at"],
    )
    return out


if __name__ == "__main__":
    run(build)
