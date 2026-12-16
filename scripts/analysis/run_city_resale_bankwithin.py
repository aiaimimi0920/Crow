"""Run current and prior-year bank ranks on exactly the same pairs."""

from . import city_resale_bankwithin as model
from .city_fold_harness import run
from .city_resale_chainbias import audit, metrics
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-citybank-20261216-v1.json"
PARENT_SHA = "7a3445282f35d5957a35bde878335706b7c648c485eeff3bf1e13a375ce431f4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKWITHIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9f627e6a0140d2988ba7689d41520d491da8cc8c599aa5f091772fe00c66948e"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        if (
            max(w["issued_on"] for w in g["windows"])
            >= doc["earliest_bank_retrieval"][:10]
        ):
            raise ValueError("review bank clock")
        quotes = doc["publication_proxy"][stage]["quotes"]
        tape = model.replay(g, cal, {"initial": 2, "revision": 1}[stage], quotes)
        mech = model.mechanism(tape)
        z = results[stage] = {
            "checks": {"independent": False, "mechanism": mech["ok"]},
            "mechanism": mech,
            "results": {},
            "corrections": {
                w["origin"]: [w["last"], w["moves"]] for w in tape if w["moves"]
            },
        }
        for name in ("primary", "other48", "market16"):
            keys = g["groups"][name]
            seq = tape if name == "primary" else tape[19:]
            q = z["results"][name] = audit(seq, keys)
            if q["all"]["scores"]["A"] != g["results"][name]["all"]["scores"]["A"]:
                raise ValueError("baseline changed")
            q["late"] = metrics([w for w in seq if w["origin"] >= "2022-01"], keys)
            z["checks"][name] = q["direction_ok"]
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankwithin"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
