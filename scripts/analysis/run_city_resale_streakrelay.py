"""Same targets, alternate bases and matched reversals without peeking across editions."""

from . import city_resale_streakrelay as model
from .city_fold_harness import run
from .city_resale_callpair import LEDGER
from .city_resale_streaklease import additions, first
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streaklease import EXIT
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-streakcross-20261216-v1.json"
PARENT_SHA = "969644be96a4a20d4e629f5d03ae7b296dcd27819b0c5b493613a374a5ae8ce0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STREAKRELAY_PROTOCOL_20261216.md"
PROTOCOL_SHA = "5f142a081c81b4f4c4f11e3eb7184e723fe0482c46616bc77dda68abd0ee251d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, alarms, raw = [read(doc, name) for name in (PANEL, EXIT, LEDGER)]
    exclude = model.date_sets(doc)
    results = {}
    for stage, g in panel.items():
        prev = doc["publication_proxy"][stage]
        tape = model.select(panel, stage, cal, prev["rows"], alarms[stage]["rows"])
        z = results[stage] = score(g, tape, cal)
        for k, r in z["signal"].items():
            ledger = z["audit"][k]["ledger"]
            r["same"] = model.breakdown(
                [v for v in ledger if "C" in v["actions"]], exclude
            )
            r["controls"] = model.controls(prev["audit"][k]["ledger"])
            r["added"] = additions(tape if k == "primary" else tape[19:], ledger)
            r["added"]["D"]["no_bj"] = sum(
                v["net"]
                for v in ledger
                if "B" not in v["actions"] and v["city"] != "北京"
            )
            if (
                z["results"][k]["all"]["scores"]["B"]
                != alarms[stage]["results"][k]["all"]["scores"]["P"]
            ):
                raise ValueError("different alarm benchmark")
        z["transfer"] = {
            name: model.transfer(g, stage, cal, raw, name, exclude)
            for name in ("joint", "market52", "market16")
        }
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_streakrelay"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first={k: first(results, k) for k in ("primary", "other48", "market16")},
        excluded=[sorted(s) for s in exclude[1:]],
    )
    return out


if __name__ == "__main__":
    run(build)
