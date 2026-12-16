"""Screen the policy transmission hypothesis, not its explanatory ablations."""

from __future__ import annotations

from collections import Counter

from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_direction_metrics import scores
from .city_reversal_metrics import paired

CONTROLS = ("pivot", "previous", "rate_only", "credit_only", "with_price")


def opportunities(ws: list[dict]) -> dict:
    calls = [
        (w, c)
        for w in ws
        for c in w["cities"].values()
        if c["forecast_sign"]["initial"] < 0
    ]

    def tally(rows: list[tuple[dict, dict]]) -> dict:
        up = sum(c["observed_sign"] > 0 for _, c in rows)
        return {
            "n": len(rows),
            "origins": len({w["origin"] for w, _ in rows}),
            "up": up,
            "not_up": len(rows) - up,
            "up_rate": up / len(rows) if rows else None,
        }

    usable = [t for t in calls if t[0]["credit"]["state"] == "usable"]
    cuts = [t for t in calls if t[0]["rate"]["cut"]]
    return {
        "all": tally(calls),
        "credit_usable": tally(usable),
        "credit_growing": tally([t for t in usable if t[0]["credit"]["sign"] > 0]),
        "cut": tally(cuts),
        "cut_credit_usable": tally(
            [t for t in cuts if t[0]["credit"]["state"] == "usable"]
        ),
        "both": tally([t for t in cuts if t[1]["forecast_sign"]["candidate"] > 0]),
        "other": tally([t for t in calls if t[1]["forecast_sign"]["candidate"] <= 0]),
    }


def group(ws: list[dict], *, intervals: bool) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    return {
        **summarize(ws, intervals=intervals),
        "opportunity": opportunities(ws),
        "credit_states": dict(Counter(w["credit"]["state"] for w in ws)),
        "rate_states": dict(Counter(w["rate"]["state"] for w in ws)),
        "by_truth": {
            key: paired(
                [c for c in cs if c["observed_sign"] == sign], "candidate", "initial"
            )
            for key, sign in (("up", 1), ("down", -1), ("flat", 0))
        },
        "controls": {k: scores(cs, k) for k in CONTROLS},
    }


def evaluate(ws: list[dict], *, aggregate: bool) -> dict:
    events = sorted({w["rate"]["event"] for w in ws if w["rate"]["cut"]})
    by_event = {}
    for e in events:
        affected = [w for w in ws if w["rate"].get("event") == e]
        cs = [c for w in affected for c in w["cities"].values()]
        by_event[e] = {
            "months": len(affected),
            **paired(cs, "candidate", "initial"),
            "opportunity": opportunities(affected),
            "excluding": paired(
                [
                    c
                    for w in ws
                    if w["rate"].get("event") != e
                    for c in w["cities"].values()
                ],
                "candidate",
                "initial",
            ),
        }
    return {
        "windows": ws,
        "all": group(ws, intervals=aggregate),
        "original": group(
            [w for w in ws if w["origin"][:7] >= "2012-01"], intervals=False
        )
        if aggregate
        else None,
        "recent": group(
            [w for w in ws if w["origin"][:7] >= "2020-07"], intervals=aggregate
        ),
        "regimes": {
            k: group([w for w in ws if w["rate"]["series"] == k], intervals=False)
            for k in ("benchmark", "lpr")
        },
        "by_event": by_event,
    }


def decision(proxy: dict) -> dict:
    def improves(g: dict) -> bool:
        a, b = [g["overall"][k]["balanced"] for k in ("initial", "candidate")]
        return acceptable(g, gain=True) and a is not None and b is not None and b > a

    first = proxy["aggregate"]["initial"]
    revision = proxy["aggregate"]["revision"]
    full = first["all"]
    wins = full["overall"]["candidate"]["hits"]
    checks = {
        "initial_full": improves(full),
        "initial_recent": improves(first["recent"]),
        "beats_pivot": wins > full["controls"]["pivot"]["hits"],
        "beats_vote": wins > full["controls"]["previous"]["hits"],
        "three_cities": sum(
            acceptable({"overall": v}, gain=True) for v in full["by_city"].values()
        )
        >= 3,
        "two_bands": sum(
            acceptable(b["initial"]["all"], gain=True) for b in proxy["sizes"].values()
        )
        >= 2,
        "exclude_year": bool(full["exclude_year"])
        and all(v["n"] and v["net"] >= 0 for v in full["exclude_year"].values()),
        "exclude_event": bool(first["by_event"])
        and all(
            v["excluding"]["n"] and v["excluding"]["net"] >= 0
            for v in first["by_event"].values()
        ),
        "both_regimes": all(
            first["regimes"][k]["overall"]["net"] > 0 for k in ("benchmark", "lpr")
        ),
        "revision": all(acceptable(revision[g], gain=False) for g in ("all", "recent")),
    }
    return {
        "checks": checks,
        "eligible_for_independent_validation": all(checks.values()),
    }
