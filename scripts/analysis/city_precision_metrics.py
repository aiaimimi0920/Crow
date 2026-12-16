"""Separate early-warning discrimination from the cost of changing a sign."""

from __future__ import annotations

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_breadth_metrics import summarize
from .city_direction_metrics import hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP


def risk(cs: list[dict]) -> dict:
    warned = [c for c in cs if c["warning"]]
    quiet = [c for c in cs if not c["warning"]]
    detected = sum(not hit(c, "initial") for c in warned)
    missed = sum(not hit(c, "initial") for c in quiet)
    errors = detected + missed
    return {
        "n": len(cs),
        "warned": len(warned),
        "detected_errors": detected,
        "false_alarms": len(warned) - detected,
        "missed_errors": missed,
        "error_recall": detected / errors if errors else None,
        "warned_error_rate": detected / len(warned) if warned else None,
        "quiet_error_rate": missed / len(quiet) if quiet else None,
        "higher_risk": bool(
            warned and quiet and detected * len(quiet) > missed * len(warned)
        ),
        "by_reason": {
            tag: scores([c for c in warned if c["warning"] == tag], "initial")
            for tag in ("tick_sensitive", "divergent")
        },
    }


def evaluate(ws: list[dict], *, intervals: bool = False) -> dict:
    result = summarize(ws, intervals=intervals)
    cs = [c for w in ws for c in w["cities"].values()]
    result["risk"] = risk(cs)
    result["half_guard"] = scores(cs, "half_guard")
    result["vs_guard"] = paired(cs, "candidate", "half_guard")
    result["risk_by_city"] = {
        k: risk([w["cities"][k] for w in ws]) for k in TRAIN_CITIES
    }
    return result


def selection(main: dict, bands: dict) -> dict:
    base = main["initial"]
    warning = {
        "initial": base["risk"]["higher_risk"],
        "revision": main["revision"]["risk"]["higher_risk"],
        "three_cities": sum(x["higher_risk"] for x in base["risk_by_city"].values())
        >= 3,
        "two_bands": sum(x["initial"]["risk"]["higher_risk"] for x in bands.values())
        >= 2,
    }
    flips = {}
    for name in ("initial", "revision"):
        o = main[name]["overall"]
        x, y = o["initial"], o["candidate"]
        flips[name + "_hits"] = o["net"] > 0
        flips[name + "_balanced"] = (
            x["balanced"] is not None
            and y["balanced"] is not None
            and y["balanced"] > x["balanced"]
        )
        flips[name + "_coverage"] = (
            o["n"] > 0 and y["directional_n"] >= x["directional_n"]
        )
        flips[name + "_mae"] = (
            o["mae_delta_pp"] is not None and o["mae_delta_pp"] <= EPSILON_PP
        )
    flips["three_cities"] = sum(c["net"] > 0 for c in base["by_city"].values()) >= 3
    flips["exclude_year"] = bool(base["exclude_year"]) and all(
        c["n"] > 0 and c["net"] >= 0 for c in base["exclude_year"].values()
    )
    flips["two_bands"] = (
        sum(x["initial"]["overall"]["net"] > 0 for x in bands.values()) >= 2
    )
    return {
        "warning_checks": warning,
        "retain_warning": all(warning.values()),
        "flip_checks": flips,
        "flip_for_validation": all(flips.values()),
        "revision_transfer": sum(
            x["timing"]["overall"]["net"] > 0 for x in bands.values()
        )
        >= 2,
    }
