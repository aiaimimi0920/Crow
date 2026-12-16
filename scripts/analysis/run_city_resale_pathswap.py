"""Run live-eligible pair decisions and remove discovery dates on both sides."""

from . import city_resale_originclock as scoring
from . import city_resale_pathswap as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pathvolume import PARENT as LOCAL
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathcross-20261216-v1.json"
PARENT_SHA = "024f3d06d4aaba6ed5cb4a1e4d8152ccc1820a7a574c2a17c5b9c15eeb0e9545"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHSWAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "13f530ebc95ca772fae62ab8a61fb00e45c1b3d39d14a1e1f3242390f039e734"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, local = [read(doc, f) for f in (PANEL, LOCAL)]
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= doc["earliest_volume_pdf"][:10]:
            raise ValueError("review actual retrieval")
        runs = {}
        for name, exclude in (
            ("all", set()),
            ("no_january", {"2022-01"}),
            ("no_discovery", {"2022-01", "2022-09", "2022-10", "2022-11"}),
        ):
            tape, ledger = model.replay(
                g,
                local[stage]["forecasts"],
                doc["editions"],
                cal,
                2 if stage == "initial" else 1,
                exclude,
            )
            z = runs[name] = evaluate(g, tape, cal, scoring)
            z["ballots"] = ledger
            rows = z["audit"]["joint"]["ledger"] + z["audit"]["market16"]["ledger"]
            z["sources"] = model.breakdown(rows)
            z["checks"]["source_gain"] = all(
                v["arms"]["P"]["net"] > 0 for v in z["sources"].values()
            )
            for group in ("primary", "other48", "market16"):
                for r in (z["audit"][group], z["audit"][group]["strict"]):
                    p = r["P"]
                    z["checks"][group] = (
                        z["checks"].get(group, True)
                        and min(p[k] for k in ("net", "adverse", "drop_year", "spaced"))
                        > 0
                        and p["delta"] <= 0
                    )
        results[stage] = {
            "runs": runs,
            "checks": {k: all(r["checks"].values()) for k, r in runs.items()},
        }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathswap"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_volume_pdf=doc["earliest_volume_pdf"],
    )
    return out


if __name__ == "__main__":
    run(build)
