"""Audit only: idealized scope of future data collection against J."""

from .city_fold_harness import run
from .city_resale_historyfloor import combine, panel
from .city_resale_upresponse import POOLS
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-upresponse-20261215-v1.json"
PARENT_SHA = "22b024e272869832ee6c062c3e7210ec1124e3f493b5fefe66b9ea6be5f1cc5b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HISTORYFLOOR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "322921977dc4ec05dc62a0a012a979741e60adcf3e66913554703b40ad298408"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    results = {}
    for stage, g in doc["publication_proxy"].items():
        if set(REQUIRED) != {"primary", "other48", *POOLS}:
            raise ValueError("changed scope")
        opportunities = {
            k: panel(
                g["windows"] if k == "primary" else g["windows"][19:],
                g["groups"][k],
                k == "primary",
            )
            for k in sorted(REQUIRED)
        }
        results[stage] = {**g, "opportunities": opportunities}
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_historyfloor"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        passed=False,
        diagnostic_only=True,
        latest_common_origin=combine(results, REQUIRED),
    )
    return final


if __name__ == "__main__":
    run(build)
