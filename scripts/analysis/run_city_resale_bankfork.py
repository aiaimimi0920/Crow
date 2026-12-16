"""Score city-pair split warnings separately from actionable changes."""

from . import city_resale_bankfork as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_bankwithin import PARENT as QUOTES
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankswing-20261216-v1.json"
PARENT_SHA = "2ff7670affc875e4fdc3c9a4f14dbdd1a56eecff8a3e774b1c3b67d1d90e1598"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKFORK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "eff37774002f9f889f828003d91c75a273f8f67641173245776be297686060f1"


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
        tape = model.replay(
            g, cal, {"initial": 2, "revision": 1}[stage], quotes[stage]["quotes"]
        )
        z = results[stage] = score(g, tape, cal)
        z["pairs"] = {w["origin"]: [w["last"], w["pairs"]] for w in tape}
        z["split"] = {
            "all": model.audit(tape),
            "late": model.audit(tape, "2022-01"),
            "others": model.audit(tape, "2022-01", "北京"),
        }
        z["checks"]["split"] = all(
            not q["brier"]["empty"] and min(q["brier"]["ci"][0][1:]) > 0
            for q in z["split"].values()
        )
        for name in z["signal"]:
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankfork"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
