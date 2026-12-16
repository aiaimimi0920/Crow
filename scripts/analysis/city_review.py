"""Match two issue dates without assigning a later update to an earlier risk flag."""

from __future__ import annotations

from datetime import date
from math import isclose

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_precision import calls
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP, Bulletin, Clock

FLAGS = ("existing", "additional", "none")


def flag(warning: str | None, conflict: bool) -> str:
    if warning not in (None, "tick_sensitive", "divergent"):
        raise ValueError("unrecognized original warning")
    return "existing" if warning else "additional" if conflict else "none"


def signals(rows: list[Bulletin], w: dict, clock: Clock) -> dict:
    legacy = calls(rows, date.fromisoformat(w["issued_on"]), clock)
    if any(w[k] != legacy[k] for k in ("last_observation", "target_month")):
        raise ValueError("warning and season calendars differ")
    result = {}
    for city in TRAIN_CITIES:
        c = w["cities"][city]
        base = c["forecast_pct"]["initial"]
        ref = legacy["cities"][city]
        if not isclose(
            base, ref["forecast_pct"]["initial"], abs_tol=EPSILON_PP, rel_tol=0
        ):
            raise ValueError("different warning baseline")
        conflict = direction(base) * direction(c["forecast_pct"]["candidate"]) < 0
        if conflict != c["conflict"] or (conflict and not w["cycles"]):
            raise ValueError("inconsistent season warning")
        result[city] = {
            "baseline_pct": base,
            "warning": ref["warning"],
            "season_conflict": conflict,
            "ready": bool(w["cycles"]),
            "group": flag(ref["warning"], conflict),
        }
    return result


def update(first: dict, later: dict) -> float:
    a, b = first["baseline_pct"], later["baseline_pct"]
    protect = (
        first["group"] == "none"
        and later["group"] != "none"
        and direction(a) * direction(b) < 0
    )
    return a if protect else b


def join(rows: list[Bulletin], day: dict, new: dict, clock: Clock) -> dict:
    if (
        day["origin"] != new["origin"]
        or day["origin"] != day["issued_on"]
        or day["issued_on"] >= new["issued_on"]
        or day["issued_on"][:7] != new["issued_on"][:7]
        or day["target_month"] != new["target_month"]
    ):
        raise ValueError("unmatched day and update")
    first, later = signals(rows, day, clock), signals(rows, new, clock)
    cities = {}
    for k in TRAIN_CITIES:
        old, c = day["cities"][k], new["cities"][k]
        y = c["observed_pct"]
        if (
            y is None
            or y != old["observed_pct"]
            or direction(y) != c["observed_sign"]
            or direction(y) != old["observed_sign"]
        ):
            raise ValueError("different or missing six-month labels")
        values = {
            "day": first[k]["baseline_pct"],
            "initial": later[k]["baseline_pct"],
            "pivot": c["forecast_pct"]["pivot"],
            "candidate": update(first[k], later[k]),
        }
        cities[k] = {
            "forecast_pct": values,
            "forecast_sign": {tag: direction(val) for tag, val in values.items()},
            "observed_pct": y,
            "observed_sign": direction(y),
            "day_signals": first[k],
            "updated_signals": later[k],
        }
    return {
        "origin": day["origin"],
        "issued_on": new["issued_on"],
        "target_month": new["target_month"],
        "cities": cities,
    }


def _risk(cs: list[dict], ref: str) -> dict:
    wrong = sum(not hit(c, ref) for c in cs)
    return {"n": len(cs), "wrong": wrong, "rate": wrong / len(cs) if cs else None}


def _increment(cs: list[dict], stage: str, ref: str) -> dict:
    def subset(group: str) -> dict:
        return _risk(
            [c for c in cs if c[stage]["ready"] and c[stage]["group"] == group], ref
        )

    a, b = subset("additional"), subset("none")
    return {
        "additional": a,
        "none": b,
        "higher": bool(a["n"] and b["n"] and a["rate"] > b["rate"]),
    }


def diagnostics(ws: list[dict]) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    result = {}
    for tag, stage, ref in (
        ("initial", "day_signals", "day"),
        ("revision", "updated_signals", "initial"),
    ):
        groups = {}
        for name in FLAGS:
            subset = [c for c in cs if c[stage]["group"] == name]
            groups[name] = _risk(subset, ref)
            if tag == "initial":
                groups[name]["update_vs_day"] = paired(subset, "initial", "day")
        result[tag] = {
            "overall": _risk(cs, ref),
            "groups": groups,
            "ready": _increment(cs, stage, ref),
        }
    result["by_city"] = {
        k: _increment([w["cities"][k] for w in ws], "day_signals", "day")
        for k in TRAIN_CITIES
    }
    result["exclude_year"] = {
        y: _increment(
            [c for w in ws if w["origin"][:4] != y for c in w["cities"].values()],
            "day_signals",
            "day",
        )
        for y in sorted({w["origin"][:4] for w in ws})
    }
    return result


def evaluate(ws: list[dict], aggregate: bool) -> dict:
    def subset(rows: list[dict]) -> dict:
        cs = [c for w in rows for c in w["cities"].values()]
        return {
            **summarize(rows, intervals=aggregate),
            "day": scores(cs, "day"),
            "pivot": scores(cs, "pivot"),
            "vs_pivot": paired(cs, "candidate", "pivot"),
            "diagnostics": diagnostics(rows),
        }

    return {
        "windows": ws,
        "all": subset(ws),
        "recent": subset([w for w in ws if w["origin"][:7] >= "2020-07"]),
    }


def decision(proxy: dict) -> dict:
    overall = proxy["aggregate"]
    main = overall["all"]
    a, b = [main["overall"][k]["balanced"] for k in ("initial", "candidate")]
    checks = {
        "all": acceptable(main, gain=True)
        and a is not None
        and b is not None
        and b > a,
        "recent": acceptable(overall["recent"], gain=True),
        "beats_pivot": main["vs_pivot"]["net"] > 0,
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "exclude_year": bool(main["exclude_year"])
        and all(x["net"] >= 0 for x in main["exclude_year"].values()),
        "two_bands": sum(
            acceptable(s["all"], gain=True) for s in proxy["sizes"].values()
        )
        >= 2,
    }
    warnings = {
        scope + "_" + stage: overall[scope]["diagnostics"][stage]["ready"]["higher"]
        for stage in ("initial", "revision")
        for scope in ("all", "recent")
    }
    diag = main["diagnostics"]
    warnings["three_cities"] = sum(x["higher"] for x in diag["by_city"].values()) >= 3
    warnings["exclude_year"] = bool(diag["exclude_year"]) and all(
        x["higher"] for x in diag["exclude_year"].values()
    )
    return {
        "checks": checks,
        "retain_protection": all(checks.values()),
        "warning_checks": warnings,
        "retain_observation": all(warnings.values()),
    }
