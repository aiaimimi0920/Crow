"""Attribution, paired scores and deletion diagnostics for the national signal."""

from __future__ import annotations

from collections import Counter

from .city_complement_metrics import improves
from .city_direction_metrics import hit
from .city_equity import compare, intervals
from .city_expectations import stable
from .city_reversal_metrics import paired
from .city_transfer_metrics import CONTROLS


def exclusions(rows: list[dict]) -> dict:
    # A report can contribute both as current observation and as prior YTD base.
    net = 0
    contributions: Counter[str] = Counter()
    for w in rows:
        change = sum(
            hit(c, "candidate") - hit(c, "union") for c in w["cities"].values()
        )
        net += change
        for month in w["signal"]["dependencies"]:
            contributions[month] += change
    return {m: net - delta for m, delta in sorted(contributions.items())}


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced city set")
    cells = [c for w in rows for c in w["cities"].values()]
    missed = [
        c for c in cells if c["forecast_sign"]["union"] < 0 and c["observed_sign"] > 0
    ]
    years = sorted({w["origin"][:4] for w in rows})
    return {
        "overall": compare(cells),
        "availability": dict(Counter(w["signal"]["status"] for w in rows)),
        "events": {
            k: compare([c for c in cells if c["event"] == k])
            for k in ("alert", "unconfirmed", "unavailable", "ineligible")
        },
        "missed_upturns": {
            "n": len(missed),
            "events": dict(Counter(c["event"] for c in missed)),
        },
        "alert_origins": [
            w["origin"]
            for w in rows
            if any(c["event"] == "alert" for c in w["cities"].values())
        ],
        "by_truth": {
            str(s): paired(
                [c for c in cells if c["observed_sign"] == s], "candidate", "union"
            )
            for s in (-1, 1)
        },
        "by_city": {
            k: compare([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "exclude_year": {
            y: paired(
                [c for w in rows if w["origin"][:4] != y for c in w["cities"].values()],
                "candidate",
                "union",
            )["net"]
            for y in years
        },
        "exclude_release": exclusions(rows),
        "intervals": intervals(rows),
    }


def decision(g: dict) -> dict:
    main = g["initial"]["all"]
    checks = {}
    for period in ("all", "recent"):
        checks["initial_" + period] = improves(g["initial"][period]["overall"], "union")
        rev = g["revision"][period]["overall"]
        checks["revision_" + period] = (
            stable(rev, "union")
            and rev["candidate"]["balanced"] is not None
            and rev["union"]["balanced"] is not None
            and rev["candidate"]["balanced"] >= rev["union"]["balanced"]
        )
    for key in ("exclude_year", "exclude_release"):
        checks[key] = bool(main[key]) and min(main[key].values()) >= 0
    extra = {
        period + "_vs_" + k: improves(g["initial"][period]["overall"], k)
        for k in CONTROLS
        if k != "union"
        for period in ("all", "recent")
    }
    extra["positive_blocks"] = all(
        main["intervals"][b]["hit_delta_pp"][0] > 0 for b in (12, 24)
    )
    return {
        "checks": checks,
        "additional": extra,
        "rule_passed": all(checks.values()),
        "candidate_passed": all(checks.values()) and all(extra.values()),
    }
