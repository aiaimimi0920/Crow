"""Predeclared stock-market veto of an unconfirmed one-month housing reversal."""

from __future__ import annotations

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_complement import combine
from .city_complement_metrics import improves
from .city_direction import direction
from .city_direction_metrics import error, hit, scores
from .city_equity_source import Quotes
from .city_expectations import stable
from .city_reversal_metrics import paired
from .city_size_stability import sample
from .city_transfer_metrics import CONTROLS


def decide(values: dict, side: int | None) -> dict:
    pct = {k: values[k] for k in CONTROLS}
    a = pct["initial"]
    event, u = combine(a, pct["pivot"], pct["vote"])
    if u != pct["union"]:
        raise ValueError("different union control")
    category = "other"
    if event == "pivot_only":
        if side is None:
            category = "missing"
        elif side == direction(a):
            category = "veto"
        else:
            category = "keep"
    pct["candidate"] = a if category == "veto" else u
    return {
        "event": category,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(w: dict, stage: str, quotes: Quotes) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    end = add_months(base, {"initial": -2, "revision": -1}[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(base, 1)
        or (origin == at) != (stage == "initial")
        or str(end)[:7] != w["last_observation"]
        or str(add_months(base, 6))[:7] != w["target_month"]
    ):
        raise ValueError("different issue calendar")
    signal = quotes.signal(w["last_observation"], w["issued_on"], actual=False)
    if quotes.signal(w["last_observation"], w["issued_on"], actual=True) is not None:
        raise ValueError("unexpected actual-clock quotes in historical replay")
    cities = {
        k: decide(c["forecast_pct"], None if signal is None else signal["side"])
        for k, c in w["cities"].items()
    }
    return {k: v for k, v in w.items() if k not in ("cities", "label_ready")} | {
        "signal": signal,
        "cities": cities,
    }


def score(w: dict, stage: str, quotes: Quotes) -> dict:
    out = project(w, stage, quotes)
    for city, c in out["cities"].items():
        truth = w["cities"][city]
        c.update(
            observed_sign=truth["observed_sign"], observed_pct=truth["observed_pct"]
        )
    return {**out, "label_ready": w["label_ready"]}


def compare(cs: list[dict]) -> dict:
    return {
        **paired(cs, "candidate", "union"),
        **{k: scores(cs, k) for k in (*CONTROLS, "candidate")},
        "against": {k: paired(cs, "candidate", k) for k in CONTROLS},
    }


def intervals(ws: list[dict]) -> dict:
    def delta(c: dict) -> tuple[int, float]:
        return (
            int(hit(c, "candidate")) - int(hit(c, "union")),
            error(c, "candidate") - error(c, "union"),
        )

    counts = np.array([[delta(c) for c in w["cities"].values()] for w in ws])
    values = counts.sum(axis=1)
    result = {}
    for block in (12, 24):
        ids = sample([w["origin"] for w in ws], block)
        bounds = np.quantile(values[ids].sum(axis=1), [0.025, 0.975], axis=0) / (
            counts.shape[0] * counts.shape[1]
        )
        result[block] = {
            "hit_delta_pp": (100 * bounds[:, 0]).tolist(),
            "mae_delta_pp": bounds[:, 1].tolist(),
        }
    return result


def summary(ws: list[dict]) -> dict:
    if not ws or any(w["cities"].keys() != ws[0]["cities"].keys() for w in ws):
        raise ValueError("unbalanced equity panel")
    cells = [c for w in ws for c in w["cities"].values()]
    if any(
        c["forecast_sign"]["union"] != c["forecast_sign"]["candidate"]
        and c["event"] != "veto"
        for c in cells
    ):
        raise ValueError("unexpected intervention")
    return {
        "overall": compare(cells),
        "missing_months": sum(w["signal"] is None for w in ws),
        "disputed_months": [
            w["origin"] for w in ws if w["signal"] and w["signal"]["different_anchor"]
        ],
        "events": {
            k: compare([c for c in cells if c["event"] == k])
            for k in ("veto", "keep", "missing", "other")
        },
        "by_city": {k: compare([w["cities"][k] for w in ws]) for k in ws[0]["cities"]},
        "by_truth": {
            str(s): paired(
                [c for c in cells if c["observed_sign"] == s], "candidate", "union"
            )
            for s in (-1, 1)
        },
        "exclude_year": {
            year: paired(
                [
                    c
                    for w in ws
                    if w["origin"][:4] != year
                    for c in w["cities"].values()
                ],
                "candidate",
                "union",
            )
            for year in sorted({w["origin"][:4] for w in ws})
        },
        "intervals": intervals(ws),
    }


def decision(g: dict) -> dict:
    initial = g["initial"]
    main = initial["all"]
    checks = {}
    for period in ("all", "recent"):
        checks["initial_" + period] = improves(initial[period]["overall"], "union")
        r = g["revision"][period]["overall"]
        checks["revision_" + period] = (
            stable(r, "union")
            and r["candidate"]["balanced"] is not None
            and r["union"]["balanced"] is not None
            and r["candidate"]["balanced"] >= r["union"]["balanced"]
        )
    checks["both_signs"] = all(
        x["n"] > 0 and x["net"] >= 0 for x in main["by_truth"].values()
    )
    checks["exclude_year"] = all(x["net"] >= 0 for x in main["exclude_year"].values())
    extra = {
        period + "_vs_" + k: improves(initial[period]["overall"], k)
        for k in CONTROLS
        if k != "union"
        for period in ("all", "recent")
    }
    extra["positive_blocks"] = all(
        main["intervals"][length]["hit_delta_pp"][0] > 0 for length in (12, 24)
    )
    return {
        "filter_checks": checks,
        "additional": extra,
        "filter_passed": all(checks.values()),
        "candidate_passed": all(checks.values()) and all(extra.values()),
    }
