"""Replay the price brake on a frozen shadow calibration ledger."""

from .city_fold_harness import run
from .city_resale_landentry import GROUPS
from .city_resale_pacebrake import passes, report, totals
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pacefeedback-20261217-v1.json"
PARENT_SHA = "776ca80942fbd0d72bf8fd882d51ad1ab05673ec3e7c4f3de17d84d7bdfff19b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PACEBRAKE_PROTOCOL_20261217.md"
PROTOCOL_SHA = "0494e06ddbbbfb2cffc9bb4a2c3c4f7bfc5c1c2cc95720bcbfb95a2abb51083f"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for s, g in read(doc, PANEL).items():
        prior = doc["publication_proxy"][s]
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        lag = {"initial": 2, "revision": 1}[s]
        peers = set(g["groups"]["other48"])
        months = {
            r["origin"]
            for name in GROUPS
            for r in prior[name]["ledger"]
            if r["delta"]["R"]
        }
        batches = {t: totals(cal, t, issued[t], lag, peers) for t in sorted(months)}
        z = results[s] = {"checks": {"independent": False}}
        for name in GROUPS:
            origins = list(issued)[0 if name == "primary" else 19 :]
            q = z[name] = report(prior[name], batches, origins, g["groups"][name])
            z["checks"][name] = passes(q)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pacebrake"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
