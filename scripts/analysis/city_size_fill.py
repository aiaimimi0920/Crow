"""Keep newly available inputs distinct from newly observable outcomes."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar, calendar
from .city_complement import schedule
from .city_direction import direction, records
from .city_direction_metrics import scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP, Clock
from .city_size_vote import change, reconstruct, verify
from .city_synchrony import calls
from .run_city_precision import AS_OF


def extend(data: dict, clock: Clock) -> dict[str, Calendar]:
    series = sorted(
        (s for name in ("extra", "early", "recent", "fill") for s in data[name]),
        key=lambda s: s["observation_month"],
    )
    if len(series) != 166 or series[0]["observation_month"] != "2013-01":
        raise ValueError("unexpected extended size span")
    return {
        b: calendar(
            records([{**s, "city_indices": s["bands"][b]} for s in series], AS_OF),
            clock,
        )
        for b in BANDS
    }


def size_window(cal: Calendar, day: str, stage: str, prior: dict | None) -> dict:
    origin = date.fromisoformat(day)
    base = origin.replace(day=1)
    last = add_months(base, -2 if stage == "initial" else -1)
    at = origin if stage == "initial" else cal[last][0]
    target = add_months(base, 6)
    if (
        origin.day != 12
        or stage not in ("initial", "revision")
        or (stage == "revision" and (at <= origin or at.replace(day=1) != base))
    ):
        raise ValueError("invalid issue day")
    inputs = reconstruct(cal, last, at)
    if inputs is None:
        raise ValueError("unavailable size input")
    timing = {
        "origin": day,
        "issued_on": str(at),
        "last_observation": str(last)[:7],
        "target_month": str(target)[:7],
    }
    if prior is not None:
        if any(prior[k] != value for k, value in timing.items()):
            raise ValueError("prior issue or target changed")
        verify(cal, prior, inputs)
        return {**timing, "cities": prior["cities"], "new": False}
    cities = calls({k: inputs[k]["initial"] for k in TRAIN_CITIES}, cal[last][1])
    for k, c in cities.items():
        y = change(cal, target, 6, k)
        c.update(observed_pct=y, observed_sign=direction(y))
    return {**timing, "cities": cities, "new": True}


def band_scores(ws: list[dict]) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    return {
        "months": len(ws),
        **{key: scores(cs, key) for key in ("initial", "pivot", "candidate")},
        "vs_initial": paired(cs, "candidate", "initial"),
        "vs_pivot": paired(cs, "candidate", "pivot"),
    }


def size_ledger(cal: Calendar, prior: dict, extra: list[dict]) -> dict:
    eligible = schedule(cal, AS_OF)
    out = {}
    for stage, days in eligible.items():
        old = prior[stage]["windows"] + (extra if stage == "revision" else [])
        known = {w["origin"]: w for w in old}
        if len(known) != len(old) or not known.keys() <= set(days):
            raise ValueError("duplicate or lost prior size origin")
        rows = [size_window(cal, d, stage, known.get(d)) for d in days]
        out[stage] = {
            "windows": rows,
            "all": band_scores(rows),
            "old": band_scores([w for w in rows if not w["new"]]),
            "added": band_scores([w for w in rows if w["new"]]),
        }
    return out


def incremental(before: list[dict], after: list[dict]) -> dict:
    added = []
    for old, new in zip(before, after, strict=True):
        if old == new:
            continue
        if old["size_ready"] or not new["size_ready"]:
            raise ValueError("changed original prediction outside new inputs")
        if any(
            old[k] != new[k]
            for k in ("origin", "issued_on", "last_observation", "target_month")
        ):
            raise ValueError("changed origin calendar")
        for k in TRAIN_CITIES:
            a, b = old["cities"][k], new["cities"][k]
            if any(a[f] != b[f] for f in ("observed_pct", "observed_sign")):
                raise ValueError("changed market truth")
            for f in ("forecast_sign", "forecast_pct"):
                if any(
                    a[f][key] != b[f][key] or a[f][ref] != b[f][key]
                    for key, ref in (("initial", "vote"), ("pivot", "candidate"))
                ):
                    raise ValueError("changed comparator or invalid old fallback")
        added.append(new)
    cs = [c for w in added for c in w["cities"].values()]
    return {
        "origins": [w["origin"] for w in added],
        **{
            key: {
                **paired(cs, key, ref),
                "before": scores(cs, ref),
                "after": scores(cs, key),
            }
            for key, ref in (("vote", "initial"), ("candidate", "pivot"))
        },
    }


def replicated(stage: str, result: dict) -> bool:
    return (
        result["n"] > 0
        and result["net"] >= (1 if stage == "initial" else 0)
        and result["after"]["directional_n"] >= result["before"]["directional_n"]
        and result["mae_delta_pp"] <= EPSILON_PP
    )
