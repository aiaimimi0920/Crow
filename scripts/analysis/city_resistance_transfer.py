"""Reconstruct the frozen forecasts on disjoint cities without refitting."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, forecast
from .city_breadth_source import BANDS
from .city_breadth_trend import DATES
from .city_conditional import estimate, features, local
from .city_diffusion import project as baseline
from .city_direction import direction
from .city_pressure_flow import opposition
from .city_region import score
from .city_resistance_source import GROUPS
from .city_reversal_metrics import paired
from .city_timing import decide as timing
from .city_transfer import Groups, Panel
from .run_city_resistance import decide
from .run_city_scenario_shift import scenario


def propose(
    c: dict, basket: dict, votes: dict, m: date, r: int, prob: dict | None
) -> dict:
    risk = forecast({**c, "pooled": None, "excluded": None}, None)["high_risk"]
    u = c["forecast_pct"]["union"]
    prior = timing(u, risk, basket, False)["forecast_pct"]
    side = direction(u)
    eligible = (
        m >= date(2013, 6, 1)
        and risk is False
        and side * (basket["up"] - basket["down"]) > 0
    )
    amend = eligible and opposition(side, *(votes[k] for k in "SWC"))["Q"]
    q = -u / 2 if amend else prior["A"]
    proposed = q
    if r and prob:
        cond = prob["up" if r > 0 else "down"]
        if direction(q) * direction(cond - 0.5) < 0:
            proposed = -q / 2
    return {**prior, "Q": q, "B": proposed}


def inputs(schedule: dict, stage: str) -> list[dict]:
    def windows(key: str) -> list:
        return schedule[key]["publication_proxy"]["external"][stage]["windows"]

    rows = []
    for t, s, c in zip(
        windows("timing"),
        windows("scenario-shift"),
        windows("conditional"),
        strict=True,
    ):
        if (
            any(t[k] != s[k] or t[k] != c[k] for k in DATES)
            or t["basket"]["available_on"] > t["issued_on"]
        ):
            raise ValueError("unmatched market clock")
        if scenario(s["P"], s["votes"]) != s["R"] or bool(c["fit"]) != bool(s["P"]):
            raise ValueError("changed scenario")
        rows.append(
            {
                **{k: t[k] for k in DATES},
                "basket": t["basket"],
                "votes": s["votes"],
                "P": s["P"],
                "R": s["R"],
                "fit": c["fit"],
            }
        )
    if len(rows) != 156 or rows[-70]["origin"] != "2020-07-12":
        raise ValueError("changed external calendar")
    return rows


def project(data: Panel, groups: Groups, stage: str, w: dict) -> dict:
    at = date.fromisoformat(w["issued_on"])
    m = date.fromisoformat(w["reference_month"] + "-01")
    prices, bands = data
    cities = tuple(k for group in groups.values() for k in group)
    if (
        set(cities) != prices[m][1].keys()
        or len(set(cities)) != len(cities)
        or set(cities).intersection((*BASKET, *HOLDOUT_CITIES))
        or prices[m][0] > at
    ):
        raise ValueError("unavailable price or invalid city groups")
    probs = {}
    if w["fit"]:
        z = local(features(prices, m, at, cities))
        probs = {k: estimate(w["fit"], v) for k, v in zip(cities, z, strict=True)}
        if any(direction(p["P"] - 0.5) != w["P"] for p in probs.values()):
            raise ValueError("changed market odds")
    cells = {}
    missing = []
    for name, group in groups.items():
        complete = all(
            cal[h][0] <= at and set(group) <= cal[h][1].keys()
            for cal in bands.values()
            for h in (m, add_months(m, -1), add_months(m, -2))
        )
        if not complete:
            missing.append(name)
        available = data if complete else (prices, {k: {} for k in BANDS})
        call = baseline(
            available,
            {name: group},
            stage,
            {**w, "last_observation": w["reference_month"]},
        )
        if not call:
            raise ValueError("unavailable baseline")
        for k, c in call["cities"].items():
            before = propose(c, w["basket"], w["votes"], m, w["R"], probs.get(k))
            cells[k] = decide(data, k, m, at, before)
    return {
        **{k: w[k] for k in (*DATES, "R")},
        "cities": cells,
        "incomplete": missing,
        "visible_through": w["reference_month"],
    }


def replay(
    data: Panel,
    groups: Groups,
    stage: str,
    schedule: list[dict],
    expected: list[dict],
    audit: bool = False,
) -> list[dict]:
    calls = [project(data, groups, stage, w) for w in schedule]
    rows = []
    for call, old in zip(calls, expected, strict=True):
        row = score(data[0], call, {**old, "visible_through": old["reference_month"]})
        if audit and (row["cities"] != old["cities"] or row["incomplete"]):
            raise ValueError(
                f"{row['origin']}: failed external forecast reconciliation"
            )
        rows.append(row)
    return rows


def nonoverlap(rows: list[dict]) -> dict:
    next_at: dict[str, int] = {}
    retained = []
    for i, w in enumerate(rows):
        for k, c in w["cities"].items():
            s = c["forecast_sign"]
            if s["B"] != s["Q"] and i >= next_at.get(k, 0):
                retained.append(c)
                next_at[k] = i + 6
    return paired(retained, "B", "Q")


def groups_delta(rows: list[dict]) -> dict:
    return {
        name: paired([w["cities"][k] for w in rows for k in group], "B", "Q")
        for name, group in GROUPS.items()
    }
