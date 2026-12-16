"""Score same-time paired forecasts and distinguish seasonal warnings from short trends."""

from __future__ import annotations

from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_direction_metrics import hit, scores
from .city_reversal_metrics import paired


def risk(cells: list[dict]) -> dict:
    def measure(conflict: bool) -> dict:
        rows = [c for c in cells if c["conflict"] == conflict]
        wrong = sum(not hit(c, "initial") for c in rows)
        return {
            "n": len(rows),
            "wrong": wrong,
            "error_rate": wrong / len(rows) if rows else None,
        }

    yes, no = measure(True), measure(False)
    return {
        "conflict": yes,
        "other": no,
        "higher": bool(yes["n"] and no["n"] and yes["error_rate"] > no["error_rate"]),
    }


def summary(ws: list[dict], *, intervals: bool = False) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    ready = [c for w in ws if w["cycles"] for c in w["cities"].values()]
    return {
        **summarize(ws, intervals=intervals),
        "pivot": scores(cs, "pivot"),
        "vs_pivot": paired(cs, "candidate", "pivot"),
        "risk": risk(ready),
        "weak": risk([c for c in ready if abs(c["forecast_pct"]["initial"]) < 0.3]),
        "other": risk([c for c in ready if abs(c["forecast_pct"]["initial"]) >= 0.3]),
    }


def evaluate(ws: list[dict], aggregate: bool) -> dict:
    return {
        "windows": ws,
        "all": summary(ws, intervals=aggregate),
        "ready": summary([w for w in ws if w["cycles"]]),
        "recent": summary(
            [w for w in ws if w["origin"][:7] >= "2020-07"], intervals=aggregate
        ),
    }


def decision(proxy: dict) -> dict:
    initial = proxy["aggregate"]["initial"]
    main = initial["all"]
    new = proxy["aggregate"]["revision"]
    a, b = [main["overall"][k]["balanced"] for k in ("initial", "candidate")]
    checks = {
        "initial": acceptable(main, gain=True)
        and a is not None
        and b is not None
        and b > a,
        "beats_pivot": main["vs_pivot"]["net"] > 0,
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "exclude_year": bool(main["exclude_year"])
        and all(x["net"] >= 0 for x in main["exclude_year"].values()),
        "recent": acceptable(initial["recent"], gain=True),
        "revision": all(acceptable(new[k], gain=False) for k in ("all", "recent")),
        "two_bands": sum(
            acceptable(s["initial"]["all"], gain=True) for s in proxy["sizes"].values()
        )
        >= 2,
    }
    warning = {
        "initial": main["risk"]["higher"],
        "recent": initial["recent"]["risk"]["higher"],
        "revision": new["all"]["risk"]["higher"],
        "weak": main["weak"]["higher"],
        "other": main["other"]["higher"],
    }
    return {
        "checks": checks,
        "eligible_for_comparison": all(checks.values()),
        "warning_checks": warning,
        "watch_only": all(warning.values()),
    }
