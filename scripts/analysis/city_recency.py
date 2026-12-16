"""A three-observation recency estimator on an unchanged, already scored calendar."""

from __future__ import annotations

from datetime import date
from math import expm1, fsum, isclose, log

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_complement_metrics import CONTROLS, improves
from .city_direction import direction
from .city_direction_metrics import scores
from .city_expectations import blocks, compare, stable
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_fill import band_scores
from .city_size_vote import change


def estimate(indices: list[float]) -> float:
    logs = [
        weight * log(index / 100)
        for weight, index in zip((1, 2, 4), indices, strict=True)
    ]
    return 100 * expm1(3 * fsum(logs) / 7)


def project(
    cal: Calendar, w: dict, *, band: bool = False, forward: bool = False
) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    last = add_months(base, -2 if origin == at else -1)
    target = add_months(base, 6)
    months = [add_months(last, i) for i in (-2, -1, 0)]
    if (
        origin.day != 12
        or at < origin
        or at.replace(day=1) != base
        or w["last_observation"] != str(last)[:7]
        or w["target_month"] != str(target)[:7]
        or any(m not in cal or cal[m][0] > at for m in months)
        or (at != origin and at != cal[last][0])
    ):
        raise ValueError("unavailable three-month window or wrong issue date")
    forecasts = {k: estimate([cal[m][1][k] for m in months]) for k in TRAIN_CITIES}
    cities = {}
    for k, r in forecasts.items():
        c = w["cities"][k]
        values = c["forecast_pct"]
        if not isclose(
            change(cal, last, 3, k), values["initial"], rel_tol=0, abs_tol=EPSILON_PP
        ):
            raise ValueError("different three-month control")
        f = {
            **values,
            ("sync" if band else "union"): values["candidate"],
            "candidate": r,
        }
        cell = {
            "forecast_pct": f,
            "forecast_sign": {name: direction(x) for name, x in f.items()},
        }
        if forward:
            if "observed_pct" in c or "observed_sign" in c:
                raise ValueError("unexpected forward outcome")
        else:
            actual = change(cal, target, 6, k)
            if (
                not isclose(actual, c["observed_pct"], rel_tol=0, abs_tol=EPSILON_PP)
                or direction(actual) != c["observed_sign"]
            ):
                raise ValueError("different six-month outcome")
            cell.update(
                observed_pct=c["observed_pct"], observed_sign=c["observed_sign"]
            )
        cities[k] = cell
    return {**w, "cities": cities}


def market(ws: list[dict]) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    years = sorted({w["origin"][:4] for w in ws})
    return {
        "overall": compare(cs),
        "was_directional": compare([c for c in cs if c["forecast_sign"]["initial"]]),
        "was_flat": compare([c for c in cs if not c["forecast_sign"]["initial"]]),
        "by_city": {k: compare([w["cities"][k] for w in ws]) for k in TRAIN_CITIES},
        "exclude_year": {
            y: paired(
                [c for w in ws if w["origin"][:4] != y for c in w["cities"].values()],
                "candidate",
                "initial",
            )
            for y in years
        },
        "intervals": blocks(ws),
    }


def size(ws: list[dict]) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    return {
        **band_scores(ws),
        "sync": scores(cs, "sync"),
        "vs_sync": paired(cs, "candidate", "sync"),
    }


def replicated(s: dict) -> bool:
    return (
        s["vs_initial"]["net"] > 0
        and s["vs_initial"]["mae_delta_pp"] <= EPSILON_PP
        and s["candidate"]["directional_n"] >= s["initial"]["directional_n"]
    )


def decision(proxy: dict) -> dict:
    main = proxy["initial"]["all"]
    checks = {
        f"{g}_vs_{k}": improves(proxy["initial"][g]["overall"], k)
        for g in ("all", "recent")
        for k in (*CONTROLS, "union")
    }
    checks.update(
        {
            "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
            "both_signs": all(
                main["overall"]["by_truth"][k]["n"]
                and main["overall"]["by_truth"][k]["net"] >= 0
                for k in ("up", "down")
            ),
            "was_directional": main["was_directional"]["net"] > 0,
            "exclude_year": bool(main["exclude_year"])
            and all(x["net"] >= 0 for x in main["exclude_year"].values()),
            "revision": all(
                stable(proxy["revision"][g]["overall"], ref)
                for g in ("all", "recent")
                for ref in ("initial", "union")
            ),
        }
    )
    sizes = {
        s: sum(replicated(v["all"]) for v in group["bands"].values())
        for s, group in proxy.items()
    }
    return {
        "checks": checks,
        "eligible_for_independent_validation": all(checks.values()),
        "replicated_bands": sizes,
        "size_replication": all(n >= 2 for n in sizes.values()),
    }
