"""A reopening signal built only from two available, same-year sales releases."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_complement import combine
from .city_direction import _local_day, direction
from .city_rolling import EPSILON_PP, Clock
from .city_transfer_metrics import CONTROLS

Sales = dict[date, tuple[date, dict]]
FIELDS = ("residential_yoy_tenths", "mortgage_yoy_tenths")


def calendar(rows: list[dict], clock: Clock) -> Sales:
    result: Sales = {}
    for row in rows:
        month = date.fromisoformat(row["observation_month"] + "-01")
        public = date.fromisoformat(row["public_by_day"])
        taken = _local_day(row["retrieved_at"])
        checked = _local_day(row["input_available_at"])
        if (
            month.month == 1
            or public.replace(day=1) != add_months(month, 1)
            or not public <= taken <= checked
            or month in result
            or any(type(row[k]) is not int for k in FIELDS)
        ):
            raise ValueError("invalid dated YTD record")
        result[month] = (
            {"publication_proxy": public, "retrieval": checked}[clock],
            row,
        )
    return result


def signal(cal: Sales, issued: date) -> dict:
    # External series never use same-day releases, including on the revision date.
    end = max((m for m, (d, _) in cal.items() if d < issued), default=None)
    if end is None:
        return {"status": "unseen", "dependencies": []}
    prior = add_months(end, -1)
    info = {"latest": str(end)[:7], "dependencies": []}
    if end < add_months(issued.replace(day=1), -2):
        return {**info, "status": "stale"}
    if end.month == 2:
        return {**info, "status": "year_start"}
    if end == date(2023, 4, 1):
        return {**info, "status": "scope_break"}
    if prior not in cal or cal[prior][0] >= issued:
        return {**info, "status": "missing_prior"}
    now, before = cal[end][1], cal[prior][1]
    changes = [now[k] - before[k] for k in FIELDS]
    return {
        "latest": str(end)[:7],
        "dependencies": [str(prior)[:7], str(end)[:7]],
        "ready_on": str(max(cal[prior][0], cal[end][0])),
        "delta_tenths": changes,
        "status": "improving" if min(changes) > 1 else "other",
    }


def forecast(pct: dict, status: str) -> dict:
    f = {k: pct[k] for k in CONTROLS}
    a = f["initial"]
    _, u = combine(a, f["pivot"], f["vote"])
    if u != f["union"]:
        raise ValueError("changed union comparison")
    opportunity = direction(a) < 0 and u == a and f["recency"] - a > EPSILON_PP
    event = "ineligible"
    if opportunity:
        event = {"improving": "alert", "other": "unconfirmed"}.get(
            status, "unavailable"
        )
    f["candidate"] = -a / 2 if event == "alert" else u
    return {
        "forecast_pct": f,
        "forecast_sign": {k: direction(v) for k, v in f.items()},
        "event": event,
    }


def project(w: dict, stage: str, cal: Sales) -> dict:
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    first = origin.replace(day=1)
    lag = {"initial": -2, "revision": -1}[stage]
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (origin == at) != (stage == "initial")
        or str(add_months(first, lag))[:7] != w["last_observation"]
        or str(add_months(first, 6))[:7] != w["target_month"]
    ):
        raise ValueError("wrong housing calendar")
    info = signal(cal, at)
    return {
        **{
            k: w[k] for k in ("origin", "issued_on", "last_observation", "target_month")
        },
        "signal": info,
        "cities": {
            k: forecast(c["forecast_pct"], info["status"])
            for k, c in w["cities"].items()
        },
    }


def score(w: dict, stage: str, cal: Sales) -> dict:
    result = project(w, stage, cal)
    for k, c in result["cities"].items():
        truth = w["cities"][k]
        c.update(
            observed_pct=truth["observed_pct"], observed_sign=truth["observed_sign"]
        )
    return {**result, "label_ready": w["label_ready"]}
