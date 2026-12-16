"""No-fit, t+1..t+6 city direction comparison, with a matching magnitude."""

from __future__ import annotations

from datetime import date, datetime
from math import expm1, isclose

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_legacy import BEIJING
from .city_market import LOOKBACK, MAX_RELEASE_LAG, Release
from .city_regime import classify
from .city_rolling import EPSILON_PP, HORIZON, Bulletin, Clock, replay

POLICIES = ("half_guard", "consensus", "median", "local", "peer")
BASE = "half_guard"
CANDIDATE = "consensus"


def direction(value: float) -> int:
    return 0 if abs(value) <= EPSILON_PP else 1 if value > 0 else -1


def _local_day(value: str) -> date:
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("publication and retrieval require timezone")
    return stamp.astimezone(BEIJING).date()


def records(sources: list[dict], as_of: date) -> list[Bulletin]:
    """Only decode the pinned input after its digest has been checked."""
    rows: list[Bulletin] = []
    for s in sources:
        month = date.fromisoformat(s["observation_month"] + "-01")
        if rows and month != add_months(rows[-1].release.month, 1):
            raise ValueError("nonconsecutive source")
        actual = _local_day(s["input_available_at"])
        if actual > as_of:
            raise ValueError("input beyond analysis cutoff")
        public = (
            date.fromisoformat(s["public_by_day"])
            if "public_by_day" in s
            else _local_day(s["published_at"])
        )
        rows.append(Bulletin(Release(month, actual, s["city_indices"], False), public))
    return rows


def estimates(fixed: float, d: float, x: float, z: float) -> dict[str, float]:
    """x and z are three-month log speeds, not price changes in percent."""
    return {
        BASE: fixed,
        CANDIDATE: 100 * expm1(HORIZON * (x + z) / 4),
        "median": 100 * expm1(HORIZON * d / 2),
        "local": 100 * expm1(HORIZON * x / 2),
        "peer": 100 * expm1(HORIZON * z / 2),
    }


def _project(cell: dict, paired: bool) -> dict:
    fixed = cell["scenario_pct"][BASE]
    preds = estimates(
        fixed, cell["median_log"], cell["local_speed"], cell["peer_speed"]
    )
    observed = cell["observed_pct"]
    if (observed is not None) != paired:
        raise ValueError("inconsistent observation status")
    return {
        "state": cell["state"],
        "median_log": cell["median_log"],
        "local_speed": cell["local_speed"],
        "peer_speed": cell["peer_speed"],
        "forecast_pct": preds,
        "forecast_sign": {k: direction(x) for k, x in preds.items()},
        "observed_pct": observed,
        "observed_sign": direction(observed) if paired else None,
    }


def windows(
    rows: list[Bulletin],
    as_of: date,
    clock: Clock,
    day: int | None,
    *,
    forward: bool = False,
) -> list[dict]:
    first = add_months(rows[0].release.month, LOOKBACK - 1 + MAX_RELEASE_LAG)
    last = add_months(rows[-1].release.month, -HORIZON)
    if forward:
        if clock != "retrieval" or day != as_of.day:
            raise ValueError("forward must use actual retrieval on the origin day")
        first = last = as_of.replace(day=1)
    if first > last:
        return []
    raw = replay(rows, first, last, as_of, clock=clock, day=day)
    result = []
    for w in classify(rows, raw):
        if w["status"] in ("paired", "target_unavailable"):
            w = {
                **w,
                "cities": {
                    city: _project(w["cities"][city], w["status"] == "paired")
                    for city in TRAIN_CITIES
                },
            }
        result.append(w)
    return result


def reconcile(windows: list[dict], frozen: list[dict]) -> None:
    if len(windows) != len(frozen):
        raise ValueError("frozen schedule changed")
    for w, prior in zip(windows, frozen, strict=True):
        if any(
            w.get(key) != prior.get(key)
            for key in ("origin", "last_observation", "target_month", "status")
        ):
            raise ValueError("frozen timeline changed")
        if "cities" not in w:
            continue
        for city in TRAIN_CITIES:
            c, old = w["cities"][city], prior["cities"][city]
            if any(
                c[key] != old[key] for key in ("state", "median_log", "observed_pct")
            ) or not isclose(
                c["forecast_pct"][BASE],
                old["cumulative_pct"][BASE][-1],
                rel_tol=0,
                abs_tol=EPSILON_PP,
            ):
                raise ValueError("frozen signal, target or comparator changed")


def segment(w: dict) -> str:
    if w["origin"][:7] <= "2012-06":
        return "early"
    return "bridge" if w["origin"][:7] < "2013-08" else "reviewed"
