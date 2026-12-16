"""Rebuild two prior calls; isolate origin months that have no same-month initial."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import scores
from .city_size_vote import change, reconstruct
from .city_size_vote import combine as vote_sizes


def combine(base: float, pivot: float, vote: float) -> tuple[str, float]:
    if any(
        v != base and (not direction(base) or v != -base / 2) for v in (pivot, vote)
    ):
        raise ValueError("unexpected comparator magnitude")
    if pivot != base:
        return ("both" if vote != base else "pivot_only"), pivot
    return ("vote_only" if vote != base else "neither"), vote


def union(w: dict, *, forward: bool = False) -> dict:
    cities = {}
    for k in TRAIN_CITIES:
        old = w["cities"][k]
        f = old["forecast_pct"]
        event, u = combine(f["initial"], f["pivot"], f["candidate"])
        if not w["size_ready"] and event in ("both", "vote_only"):
            raise ValueError("size vote before release")
        pct = {
            "initial": f["initial"],
            "pivot": f["pivot"],
            "vote": f["candidate"],
            "candidate": u,
        }
        cities[k] = {
            "event": event,
            "forecast_pct": pct,
            "forecast_sign": {name: direction(v) for name, v in pct.items()},
        }
    for k, c in cities.items():
        old = w["cities"][k]
        if forward:
            if "observed_pct" in old or "observed_sign" in old:
                raise ValueError("unexpected forward truth")
        else:
            c.update(
                observed_pct=old["observed_pct"], observed_sign=old["observed_sign"]
            )
    return {
        **{
            k: w[k]
            for k in (
                "origin",
                "issued_on",
                "last_observation",
                "target_month",
                "size_ready",
            )
        },
        "cities": cities,
    }


def schedule(cal: Calendar, as_of: date) -> dict[str, list[str]]:
    # A missing bridge month cannot change either the three inputs or the six labels.
    out: dict[str, list[str]] = {"initial": [], "revision": []}
    for target in sorted(cal):
        if any(
            (m := add_months(target, -i)) not in cal or cal[m][0] > as_of
            for i in range(6)
        ):
            continue
        t = add_months(target, -6)
        day = t.replace(day=12)
        for stage, lag in (("initial", 2), ("revision", 1)):
            last = add_months(t, -lag)
            if last not in cal:
                continue
            at = day if stage == "initial" else cal[last][0]
            if stage == "revision" and (at <= day or at.replace(day=1) != t):
                continue
            if max((m for m, (d, _) in cal.items() if d <= at), default=None) != last:
                continue
            if reconstruct(cal, last, at) is not None:
                out[stage].append(str(day))
    return out


def additional(cal: Calendar, origin: str, bands: dict[str, Calendar] | None) -> dict:
    t = date.fromisoformat(origin).replace(day=1)
    last = add_months(t, -1)
    at = cal[last][0]
    target = add_months(t, 6)
    market = reconstruct(cal, last, at)
    if market is None or at <= t.replace(day=12) or at.replace(day=1) != t:
        raise ValueError("missing revision")
    values = {}
    for k in TRAIN_CITIES:
        x = market[k]
        f = {"initial": x["initial"], "pivot": x["pivot"], "candidate": x["candidate"]}
        values[k] = {
            "last_index": x["last_index"],
            "votes": x["votes"],
            "forecast_pct": f,
            "forecast_sign": {key: direction(v) for key, v in f.items()},
        }
    row: dict = {
        "origin": origin,
        "issued_on": str(at),
        "last_observation": str(last)[:7],
        "target_month": str(target)[:7],
        "cities": values,
    }
    if bands is not None:
        inputs = {b: reconstruct(cal_b, last, at) for b, cal_b in bands.items()}
        row = union({**row, **vote_sizes(market, inputs)}, forward=True)
    for k, c in row["cities"].items():
        y = change(cal, target, 6, k)
        c.update(observed_pct=y, observed_sign=direction(y))
    return row


def audit(
    cal: Calendar, frozen: dict, as_of: date, bands: dict[str, Calendar] | None = None
) -> dict:
    real = schedule(cal, as_of)
    for stage in real:
        paired = [w["origin"] for w in frozen[stage]["windows"]]
        if paired != real["initial"] or not set(paired) <= set(real["revision"]):
            raise ValueError("changed paired price calendar")
    extra = sorted(set(real["revision"]) - set(real["initial"]))
    ws = [additional(cal, day, bands) for day in extra]
    cs = [c for w in ws for c in w["cities"].values()]
    names = (
        ("initial", "pivot", "vote", "candidate")
        if bands is not None
        else ("initial", "pivot", "candidate")
    )
    return {
        "initial_months": len(real["initial"]),
        "revision_months": len(real["revision"]),
        "revision_only": ws,
        "additional_scores": {k: scores(cs, k) for k in names},
    }
