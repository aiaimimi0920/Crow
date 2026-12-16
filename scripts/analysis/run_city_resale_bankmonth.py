"""Separate changes in the market-wide split probability from within-group selection."""

from . import city_resale_bankmonth as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_bankwithin import PARENT as QUOTES
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankfork-20261216-v1.json"
PARENT_SHA = "fcb5e8bfe2dccd737004ba0ba12a696315443fc3f1b11f1f2f3c3a98275a0555"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKMONTH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e2cdc8300bc72aeb82951a726b501a44eb9cf62c4020e4db4c29e81decfb1e14"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    quotes = read(doc, QUOTES)
    for stage, g in read(doc, PANEL).items():
        if (
            max(w["issued_on"] for w in g["windows"])
            >= doc["earliest_bank_retrieval"][:10]
        ):
            raise ValueError("review quote clock")
        prior = doc["publication_proxy"][stage]["pairs"]
        tape = model.replay(
            g, cal, {"initial": 2, "revision": 1}[stage], quotes[stage]["quotes"], prior
        )
        z = results[stage] = score(g, tape, cal)
        z["fits"] = {w["origin"]: [w["last"], w["fits"]] for w in tape}
        for tag, flag in (("matched", False), ("trained", True)):
            z[tag] = {
                name: model.audit(tape, prior, start, omit, flag)
                for name, start, omit in (
                    ("all", "", None),
                    ("late", "2022-01", None),
                    ("others", "2022-01", "北京"),
                )
            }
        z["checks"]["split"] = all(
            not q["empty"] and q["total_ci"][0] > 0
            for v in z["trained"].values()
            for q in v["contrasts"].values()
        )
        for name in z["signal"]:
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankmonth"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
