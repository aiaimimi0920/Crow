"""Rank warnings at a fixed review cost on existing out-of-time tree scores."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_rankalert import qualifies, replay, report
from .run_city_regime import _verified
from .run_city_resale_localrank import PARENT as TREES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localrank-20261215-v1.json"
PARENT_SHA = "99710a0389439721ba644b81e54926d35c84d0217a5c8f506a7127161713074a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RANKALERT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1c7c3bfa8cf844c1b4f4355db1781e64b0abfbcafb2f89766c3f8732ca7dd39c"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    parent = json.loads(_verified(OUTPUT_ROOT / TREES, doc["inputs"][TREES]))
    results: dict[str, dict] = {}
    for stage in ("initial", "revision"):
        src = parent["publication_proxy"][stage]
        g = results[stage] = {"results": {}, "checks": {}, "ledger": {}}
        for key in ("primary", "joint", "external", "market16"):
            core = key in ("primary", "joint")
            seq = replay(
                src["windows"] if key == "primary" else src["windows"][19:],
                src["groups"][key],
            )
            z = report(seq, src["results"][key], core)
            g["results"][key] = z
            g["checks"][key] = qualifies(z, core)
            g["ledger"][key] = [
                {
                    "origin": w["origin"],
                    "plan": w["plan"],
                    "counts": w["counts"],
                    "flips": [
                        k
                        for k, c in w["cities"].items()
                        if c["forecast_sign"]["W"] != c["forecast_sign"]["L"]
                    ],
                }
                for w in seq
                if w["counts"] is not None
            ]
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rankalert"
    )
    checks = [v for g in results.values() for v in g["checks"].values()]
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        passed=all(v["call"] for v in checks),
        alert_passed=all(v["alert"] for v in checks),
    )
    return out


if __name__ == "__main__":
    run(build)
