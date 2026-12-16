"""Test a single national survey veto on unsupported single-month reversals."""

from __future__ import annotations

from datetime import date, datetime
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_complement import combine
from .city_complement_metrics import CONTROLS, comparison, improves, intervals
from .city_direction import direction
from .city_direction_metrics import error, hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP, Clock
from .city_size_stability import sample
from .market_release_2026 import BEIJING


def quarter(d: date) -> str:
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def signal(surveys: dict, at: date, clock: Clock) -> dict | None:
    field = {"publication_proxy": "published_at", "retrieval": "input_available_at"}[
        clock
    ]
    quarters = [quarter(add_months(at.replace(day=1), offset)) for offset in (-6, -3)]
    if not all(q in surveys for q in quarters):
        return None
    stamps = [datetime.fromisoformat(surveys[q][field]) for q in quarters]
    if any(s.tzinfo is None for s in stamps):
        raise ValueError("missing survey timezone")
    latest = max(s.astimezone(BEIJING).date() for s in stamps)
    if latest >= at:
        return None
    shares = [surveys[q]["tenths_pct"] for q in quarters]
    previous, current = [s["up"] - s["down"] for s in shares]
    return {
        "survey": quarters[1],
        "previous": quarters[0],
        "available_day": str(latest),
        "balance_tenths": current,
        "change_tenths": current - previous,
    }


def predict(f: dict, event: str, survey: dict | None) -> dict:
    a, p, v, u = (f[k] for k in ("initial", "pivot", "vote", "candidate"))
    if combine(a, p, v) != (event, u):
        raise ValueError("invalid prior union")
    veto = bool(
        survey and event == "pivot_only" and survey["change_tenths"] * direction(p) < 0
    )
    values = {**f, "union": u, "candidate": a if veto else u}
    return {
        "event": event,
        "veto": veto,
        "forecast_pct": values,
        "forecast_sign": {k: direction(x) for k, x in values.items()},
    }


def apply(w: dict, surveys: dict, clock: Clock, *, forward: bool = False) -> dict:
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    if at < origin or at.replace(day=1) != origin.replace(day=1):
        raise ValueError("unmatched origin and issue month")
    s = signal(surveys, at, clock)
    cells = {
        k: predict(c["forecast_pct"], c["event"], s) for k, c in w["cities"].items()
    }
    for k, c in cells.items():
        old = w["cities"][k]
        if forward:
            if "observed_pct" in old or "observed_sign" in old:
                raise ValueError("unexpected forward outcome")
        else:
            c.update(
                observed_sign=old["observed_sign"], observed_pct=old["observed_pct"]
            )
    return {**w, "survey": s, "cities": cells}


def compare(cs: list[dict]) -> dict:
    result = comparison(cs)
    result["union"] = scores(cs, "union")
    result["against"]["union"] = paired(cs, "candidate", "union")
    return result


def blocks(ws: list[dict]) -> dict:
    result = intervals(ws)
    if not ws:
        return result
    monthly = [list(w["cities"].values()) for w in ws]
    gain = np.array(
        [sum(hit(c, "candidate") - hit(c, "union") for c in m) for m in monthly]
    )
    loss = np.array(
        [mean(error(c, "candidate") - error(c, "union") for c in m) for m in monthly]
    )
    for length, row in result.items():
        idx = sample([w["origin"] for w in ws], length)
        row["union"] = {
            "hit_delta_pp": (
                100
                * np.quantile(gain[idx].sum(axis=1), [0.025, 0.975])
                / sum(map(len, monthly))
            ).tolist(),
            "mae_delta_pp": np.quantile(
                loss[idx].mean(axis=1), [0.025, 0.975]
            ).tolist(),
        }
    return result


def overview(ws: list[dict]) -> dict:
    available = [w for w in ws if w["survey"] is not None]
    quarters = sorted(
        {w["survey"][key] for w in available for key in ("survey", "previous")}
    )
    pairs = [(w["survey"], c) for w in available for c in w["cities"].values()]
    cells = [c for w in ws for c in w["cities"].values()]
    return {
        "overall": compare(cells),
        "available": compare([c for _, c in pairs]),
        "current_quarters": sorted({s["survey"] for s, _ in pairs}),
        "pivot_only_available": compare(
            [c for _, c in pairs if c["event"] == "pivot_only"]
        ),
        "veto": compare([c for c in cells if c["veto"]]),
        "veto_quarters": sorted({s["survey"] for s, c in pairs if c["veto"]}),
        "veto_by_pivot_direction": {
            str(i): paired(
                [c for c in cells if c["veto"] and c["forecast_sign"]["pivot"] == i],
                "candidate",
                "union",
            )
            for i in (-1, 1)
        },
        "by_city": {k: compare([w["cities"][k] for w in ws]) for k in TRAIN_CITIES},
        "survey_standalone": {
            field: {
                "directional_n": sum(s[field] != 0 for s, _ in pairs),
                "hits": sum(
                    direction(s[field]) == c["observed_sign"] for s, c in pairs
                ),
            }
            for field in ("balance_tenths", "change_tenths")
        },
        "exclude_survey": {
            q: paired(
                [
                    c
                    for w in ws
                    if not w["survey"]
                    or q not in (w["survey"]["survey"], w["survey"]["previous"])
                    for c in w["cities"].values()
                ],
                "candidate",
                "union",
            )
            for q in quarters
        },
        "intervals": blocks(ws),
    }


def stable(o: dict, ref: str) -> bool:
    return (
        o["n"] > 0
        and o["against"][ref]["net"] >= 0
        and o["candidate"]["directional_n"] >= o[ref]["directional_n"]
        and o["against"][ref]["mae_delta_pp"] <= EPSILON_PP
    )


def decision(proxy: dict) -> dict:
    main = proxy["initial"]["all"]
    results = {
        f"{which}_vs_{k}": improves(proxy["initial"][which]["overall"], k)
        for which in ("all", "recent")
        for k in (*CONTROLS, "union")
    }
    results.update(
        {
            "three_cities": sum(g["net"] > 0 for g in main["by_city"].values()) >= 3,
            "both_signs": all(
                main["overall"]["by_truth"][k]["n"]
                and main["overall"]["by_truth"][k]["net"] >= 0
                for k in ("up", "down")
            ),
            "exclude_survey": bool(main["exclude_survey"])
            and all(r["net"] > 0 for r in main["exclude_survey"].values()),
            "revision": all(
                stable(proxy["revision"][g]["overall"], ref)
                for g in ("all", "recent")
                for ref in ("initial", "union")
            ),
        }
    )
    return {
        "checks": results,
        "eligible_for_independent_validation": all(results.values()),
    }
