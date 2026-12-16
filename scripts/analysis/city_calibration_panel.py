"""Reconcile frozen forecasts and release all six label months before learning."""

from __future__ import annotations

from datetime import date
from math import isclose, prod

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration import Example, features, forecast
from .city_direction import direction
from .city_rolling import EPSILON_PP, HORIZON, Bulletin, Clock

Calendar = dict[date, tuple[date, dict[str, float]]]


def calendar(rows: list[Bulletin], clock: Clock) -> Calendar:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unexpected calibration clock")
    out = {
        r.release.month: (
            r.release.available if clock == "retrieval" else r.published,
            r.release.indices,
        )
        for r in rows
    }
    if len(out) != len(rows):
        raise ValueError("duplicate price month")
    return out


def inputs(cal: Calendar, w: dict, review: dict, stage: str) -> dict:
    if stage not in ("initial", "revision", "forward"):
        raise ValueError("unexpected calibration stage")
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    revised = stage == "revision"
    last = add_months(base, -1 if revised else -2)
    if (
        origin.day != 12
        or at.replace(day=1) != base
        or at != (date.fromisoformat(review["issued_on"]) if revised else origin)
        or (revised and (at <= origin or cal[last][0] != at))
        or w["origin"] != review["origin"]
        or w["target_month"] != review["target_month"]
        or w["target_month"] != str(add_months(base, HORIZON))[:7]
        or w["last_observation"] != str(last)[:7]
        or max((m for m, (day, _) in cal.items() if day <= at), default=None) != last
        or any(cal[add_months(last, -i)][0] > at for i in range(6))
        or w["money"].get("public_or_taken_by", w["issued_on"]) > w["issued_on"]
    ):
        raise ValueError("misaligned or unavailable calibration inputs")
    values = {k: w["cities"][k]["forecast_pct"]["initial"] for k in TRAIN_CITIES}
    out = {}
    for k in TRAIN_CITIES:
        old = w["cities"][k]
        flags = review["cities"][k]
        if stage != "forward":
            flags = flags["updated_signals" if revised else "day_signals"]
        if flags["baseline_pct"] != values[k]:
            raise ValueError("calibration baseline changed")
        x = (
            features(k, values, cal[last][1][k], old, flags, w["money"]["sign"])
            if direction(values[k])
            else None
        )
        out[k] = {
            "initial": values[k],
            "pivot": old["forecast_pct"]["pivot"],
            "features": x,
        }
    return out


def label_months(cal: Calendar, origin: date) -> list[date]:
    months = [add_months(origin.replace(day=1), i) for i in range(1, HORIZON + 1)]
    if not all(m in cal for m in months):
        raise ValueError("missing month inside target horizon")
    return months


def mature(
    cal: Calendar, record: dict, frozen: dict, review: dict, at: date
) -> list[Example]:
    origin = date.fromisoformat(record["origin"])
    months = label_months(cal, origin)
    ready = max(cal[m][0] for m in months)
    if ready > at or str(ready) != record["label_ready"]:
        raise ValueError("immature six-month label")
    examples = []
    for k, c in record["cities"].items():
        value = 100 * (prod(cal[m][1][k] / 100 for m in months) - 1)
        y = frozen["cities"][k]["observed_pct"]
        if not isclose(value, y, abs_tol=EPSILON_PP, rel_tol=0) or any(
            old["observed_pct"] != y or old["observed_sign"] != direction(value)
            for old in (frozen["cities"][k], review["cities"][k])
        ):
            raise ValueError("changed six-month observation")
        c.update(observed_pct=y, observed_sign=direction(value))
        if c["features"] is not None:
            correct = c["forecast_sign"]["initial"] == c["observed_sign"]
            examples.append(Example(origin, ready, k, c["features"], correct))
    return examples


def replay(
    cal: Calendar, windows: list[dict], reviews: list[dict], stage: str, as_of: date
) -> list[dict]:
    history: list[Example] = []
    pending: list[tuple[dict, dict, dict]] = []
    out: list[dict] = []

    def release(at: date) -> None:
        for item in pending.copy():
            record, frozen, review = item
            if record["label_ready"] <= str(at):
                history.extend(mature(cal, record, frozen, review, at))
                pending.remove(item)

    for w, review in zip(windows, reviews, strict=True):
        at = date.fromisoformat(w["issued_on"])
        if at > as_of or (out and w["origin"][:7] <= out[-1]["origin"][:7]):
            raise ValueError("invalid calibration order or cutoff")
        release(at)
        result = forecast(at, history, inputs(cal, w, review, stage))
        for key in ("origin", "issued_on", "last_observation", "target_month"):
            result[key] = w[key]
        months = label_months(cal, at)
        result["label_ready"] = str(max(cal[m][0] for m in months))
        pending.append((result, w, review))
        out.append(result)
    release(as_of)
    if pending:
        raise ValueError("cannot score an immature horizon")
    return out


def preview(rows: list[Bulletin], w: dict, review: dict, as_of: date) -> dict:
    if (
        w["origin"] != str(as_of)
        or any(
            r["clock"] != "retrieval" or r["accuracy"] is not None for r in (w, review)
        )
        or w["last_observation"] != review["last_observation"]
        or any(
            c["observed_pct"] is not None or c["observed_sign"] is not None
            for c in w["cities"].values()
        )
    ):
        raise ValueError("expected an unscored retrieval origin")
    # No historical forecasts exist under this clock. Never seed with proxy labels.
    cal = calendar(rows, "retrieval")
    result = forecast(as_of, [], inputs(cal, w, review, "forward"))
    for key in (
        "origin",
        "issued_on",
        "last_observation",
        "target_month",
        "clock",
        "accuracy",
    ):
        result[key] = w[key]
    return result
