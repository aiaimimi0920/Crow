"""Replay all price-sensitive ancestors of the fixed N forecast, including market fitting."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import run_city_dual_trigger as dual
from . import run_city_market_force as force
from . import run_city_peer_transition as transition
from . import run_city_peer_wave as wave
from . import run_city_range as price_range
from . import run_city_range_equity as equity
from . import run_city_sustained_turn as sustained
from . import run_city_tracking_error as tracking
from .city_barometer import votes
from .city_barometer_source import GROUPS as REPLICATION
from .city_breadth_source import BANDS
from .city_breadth_trend import DATES
from .city_conditional import Training, estimate
from .city_diffusion import project
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_resale_loops import extract
from .city_resale_repair import SEP
from .city_resistance_source import GROUPS as WIDE
from .city_resistance_transfer import propose
from .city_timing_source import GROUPS as FRESH
from .city_transfer import PRIMARY as FOUR
from .city_transfer_tables import GROUPS
from .city_volume_absorption import project as absorption
from .run_city_scenario_shift import scenario
from .run_city_transfer_source import load

COHORTS = {
    "primary": FOUR,
    "external": GROUPS,
    "replication": REPLICATION,
    "fresh": FRESH,
    "wide": WIDE,
}


def replace_month(cal, changes):
    day, values = cal[SEP]
    if day != date(2015, 10, 23) or any(
        round(v * 10) != changes[k]["old"][0] for k, v in values.items()
    ):
        raise ValueError("unmatched original prices")
    return {**cal, SEP: (day, {k: changes[k]["cn"][0] / 10 for k in values})}


def size_inputs(index, files, records):
    bands = {b: {} for b in BANDS}
    evidence = {}
    for lag in range(-2, 3):
        m = add_months(SEP, lag)
        t = str(m)[:7]
        row = records[t]
        copies = [
            extract(load(index.parent, files[h], h), t, True)
            for h in row["market_pages"]
        ]
        if not copies or any(a != copies[0] for a in copies):
            raise ValueError("size copies disagree")
        for i, b in enumerate(BANDS):
            bands[b][m] = (
                date.fromisoformat(row["public_by_day"]),
                {k: v[-1][i] / 10 for k, v in copies[0].items()},
            )
        evidence[t] = row["market_pages"]
    return bands, evidence


def market_path(ref, windows, stage, finance):
    training = Training(ref, stage)
    path = {}
    for w in windows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        model = training.advance(m, date.fromisoformat(w["issued_on"]))
        if training.audit and training.audit[-1]["label_ready"] >= w["issued_on"]:
            raise ValueError("same-day training label")
        # P is independent of the city covariates.
        p = estimate(model, np.zeros(4))["P"] if model else None
        r = scenario(direction(p - 0.5) if p is not None else 0, finance[t]["votes"])
        path[t] = {"P": p, "R": r, "mature": len(training.audit)}
    return path


def local(name, w, stage, cal, ref, bands, finance):
    m = date.fromisoformat(w["reference_month"] + "-01")
    if not SEP <= m <= add_months(SEP, 2):
        # No other month uses this quote in the U/Q decision.
        return {
            k: {"forecast_pct": {a: c["forecast_pct"][a] for a in "UFAQ"}}
            for k, c in w["cities"].items()
        }
    market = votes(ref, m, date.fromisoformat(w["issued_on"]))
    inputs = {k: w[k] for k in DATES}
    inputs["last_observation"] = w["reference_month"]
    call = project((cal, bands), COHORTS[name], stage, inputs)
    if not call or not market or call["cities"].keys() != w["cities"].keys():
        raise ValueError("incomplete repricing inputs")
    return {
        k: {"forecast_pct": propose(c, market, finance["votes"], m, 0, None)}
        for k, c in call["cities"].items()
    }


def volume_window(cal, ref, stage, row, finance, r, e, v, previous):
    if any(w[k] != row[k] for w in (e, v) for k in DATES):
        raise ValueError("overlay clock changed")
    a = force.project(ref, tracking.project(cal, ref, row, {**finance, "R": r}))
    b = equity.project(price_range.project(cal, ref, stage, row, finance), e["equity"])
    calls = sustained.project(cal, ref, dual.project(a, b))
    # Only the report, not any old forecast or score, enters the lead model.
    cities = {}
    for k, c in calls.items():
        f = c["forecast_pct"]
        cities[k] = {
            "forecast_pct": {**f, "D": f["B"]},
            "volume": v["cities"][k]["volume"],
        }
    today = {**{k: row[k] for k in DATES}, "report": v["report"], "cities": cities}
    z = absorption(cal, today, previous)
    for c in z["cities"].values():
        c["forecast_pct"]["Z"] = c["forecast_pct"]["B"]
        c["forecast_sign"]["Z"] = c["forecast_sign"]["B"]
    return today, z


def replay(stage, ref, prices, bands, prior, finance, stocks, weekly, original):
    path = market_path(ref, prior["primary"][stage]["windows"], stage, finance)
    batches = defaultdict(list)
    calls = {}
    for name, p in prior.items():
        cal = prices[name]
        previous = None
        calls[name] = []
        for w, e, v in zip(
            p[stage]["windows"],
            stocks[name][stage]["windows"],
            weekly[name][stage]["windows"],
            strict=True,
        ):
            t = w["origin"]
            f = finance[t]
            r = path[t]["R"]
            if original and r != w["R"]:
                raise ValueError(f"{t}: market scenario drift")
            cells = local(name, w, stage, cal, ref, bands, f)
            row = {**{k: w[k] for k in DATES}, "cities": cells}
            previous, z = volume_window(cal, ref, stage, row, f, r, e, v, previous)
            calls[name].append(z)
            if name in PRIMARY:
                batches[t].append(z)
    for name, rows in calls.items():
        calls[name] = [
            transition.project(wave.project(prices[name], w, batches), batches)
            for w in rows
        ]
    return calls, path
