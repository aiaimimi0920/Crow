"""Compare dated turnover rankings with the direction of other cities' calls."""

from . import city_resale_weekisle as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .city_resale_weekclock import summarize
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import prepare
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-weekshift-20261216-v1.json"
PARENT_SHA = "1cb88b0b3ec717c9eb2e8b9224919a53fea4e86e75a5f75537520c69eedade10"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WEEKISLE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4b3bf9cdf5ed8acd9547a8f1ebc5e7a2796c313685070ac72637be9c3c038a1e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports, stamp = prepare(doc)
    keys = {k for r in reports for k in r["cities"]}
    if len(keys) != 10:
        raise ValueError("different coverage")
    book = model.fields(reports, doc["pools"])
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")
        prior = doc["publication_proxy"][stage]
        tape = model.replay(g, prior, book, keys)
        z = results[stage] = score(g, tape, cal)
        z["loss"] = loss(g, tape)
        late = z["delayed"] = score(
            g, model.replay(g, prior["delayed"], book, keys), cal
        )
        for q in (z, late):
            summarize(q)
            for tag, signal in q["signal"].items():
                signal.update(model.pressure(q["audit"][tag]["ledger"]))
        for tag, signal in z["signal"].items():
            delay = late["audit"][tag]["P"]
            s = z["results"][tag]["all"]["scores"]
            after = [
                r
                for r in z["audit"][tag]["ledger"]
                if "P" in r["actions"] and r["origin"] >= "2023-03"
            ]
            z["checks"]["extra_" + tag] = (
                signal["without_cd"] > 0
                and z["loss"][tag]["passed"]
                and signal["outside"]["net"] > 0
                and signal["outside"]["delta"] <= 0
                and delay["net"] >= 0
                and delay["delta"] <= 0
                and sum(r["net"] for r in after) >= 0
                and sum(r["delta"] for r in after) <= 0
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_weekisle"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        book=book,
        monthtail_available_at=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
