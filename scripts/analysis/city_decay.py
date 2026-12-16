"""Calendar-age damping of guarded city trends, without labels or fitting."""

from __future__ import annotations

from datetime import date
from math import expm1, fsum, isclose, log
from statistics import mean

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_market import LOOKBACK, MAX_RELEASE_LAG, months_between
from .city_rolling import EPSILON_PP, HORIZON, Bulletin

METHODS = ("flat", "half_guard", "joint", "decay", "equal_total")


def pct(log_changes: list[float]) -> float:
    return 100 * expm1(fsum(log_changes))


def _same(x: float, y: float) -> None:
    if not isclose(x, y, abs_tol=EPSILON_PP, rel_tol=0):
        raise ValueError("monthly path conflicts with frozen comparison")


def paths(
    drift: float, state: str, joint_weight: float, lag: int
) -> dict[str, list[float]]:
    """One log change per *scored* month. Never extrapolate through the gap."""
    if not 1 <= lag <= MAX_RELEASE_LAG:
        raise ValueError("unexpected publication lag")
    if state in ("reverse", "flat"):
        drift = 0.0
    decayed = [drift * 2 ** (-(lag + j) / LOOKBACK) for j in range(1, HORIZON + 1)]
    return {
        "flat": [0.0] * HORIZON,
        "half_guard": [drift / 2] * HORIZON,
        "joint": [drift * joint_weight] * HORIZON,
        "decay": decayed,
        "equal_total": [mean(decayed)] * HORIZON,
    }


def expand(records: list[Bulletin], windows: list[dict]) -> list[dict]:
    """Windows come from city_regime.classify on the same validated replay."""
    index = {b.release.month: b.release.indices for b in records}
    output = []
    for w in windows:
        if w["status"] not in ("paired", "target_unavailable"):
            output.append(dict(w))
            continue
        origin = date.fromisoformat(w["origin"]).replace(day=1)
        last = date.fromisoformat(w["last_observation"] + "-01")
        lag = months_between(last, origin)
        months = [add_months(origin, i) for i in range(1, HORIZON + 1)]
        if str(months[-1])[:7] != w["target_month"]:
            raise ValueError("unexpected target horizon")
        cells = {}
        for city in TRAIN_CITIES:
            c = w["cities"][city]
            estimates = paths(c["median_log"], c["state"], c["weight"], lag)
            endpoint = {k: pct(v) for k, v in estimates.items()}
            for k in ("half_guard", "joint"):
                _same(endpoint[k], c["scenario_pct"][k])
            _same(endpoint["decay"], endpoint["equal_total"])
            truth = None
            if w["status"] == "paired":
                truth = [log(index[m][city] / 100) for m in months]
                _same(pct(truth), c["observed_pct"])
            elif c["observed_pct"] is not None:
                raise ValueError("immature forecast has a target")
            cells[city] = {
                "state": c["state"],
                "median_log": c["median_log"],
                "predicted_log": estimates,
                "observed_log": truth,
                "scenario_pct": endpoint,
                "observed_pct": c["observed_pct"],
                "errors_pp": None
                if truth is None
                else {k: abs(x - c["observed_pct"]) for k, x in endpoint.items()},
            }
        output.append(
            {
                **{
                    k: w[k]
                    for k in ("origin", "last_observation", "target_month", "status")
                },
                "lag": lag,
                "ages": list(range(lag + 1, lag + HORIZON + 1)),
                "cities": cells,
            }
        )
    return output


def swap(left: dict, right: dict) -> dict:
    """Symmetric attribution of the change in joint-minus-fixed MAE for one city."""
    first = left["observed_log"]
    second = right["observed_log"]
    if (
        left["state"] != right["state"]
        or first[1:] != second[:-1]
        or any(
            left["predicted_log"][k] != right["predicted_log"][k]
            for k in ("joint", "half_guard")
        )
        or left["predicted_log"]["decay"][1:] != right["predicted_log"]["decay"][:-1]
    ):
        raise ValueError("shift requires identical signals and overlapping months")
    joint = left["scenario_pct"]["joint"]
    fixed = left["scenario_pct"]["half_guard"]

    def delta(moves: list[float]) -> float:
        y = pct(moves)
        return abs(joint - y) - abs(fixed - y)

    before, after = delta(first), delta(second)
    common = delta(first[1:])
    union = delta(first + second[-1:])
    return {
        "month_end": before,
        "day_12": after,
        "shift": after - before,
        "remove_early": ((common - before) + (after - union)) / 2,
        "add_late": ((union - before) + (after - common)) / 2,
    }


def matched(month_end: list[dict], day_12: list[dict]) -> dict:
    """Use only the same vintage in consecutive months. No duplicate middle ages."""
    lookup = {w["origin"][:7]: w for w in day_12 if w["status"] == "paired"}
    pairs = []
    for w in month_end:
        if w["status"] != "paired":
            continue
        following = add_months(date.fromisoformat(w["origin"]).replace(day=1), 1)
        other = lookup.get(str(following)[:7])
        if other is None or w["last_observation"] != other["last_observation"]:
            continue
        if w["lag"] != 1 or other["lag"] != 2:
            raise ValueError("unexpected paired ages")
        for city in TRAIN_CITIES:
            a, b = w["cities"][city], other["cities"][city]
            pairs.append((a, b, swap(a, b)))
    return {
        "all": _ages(pairs),
        "active": _ages(
            [pair for pair in pairs if pair[0]["state"] not in ("flat", "reverse")]
        ),
        "continuation": _ages(
            [pair for pair in pairs if pair[0]["state"] == "continue"]
        ),
    }


def _ages(pairs: list[tuple[dict, dict, dict]]) -> dict:
    means = {}
    for age in range(2, HORIZON + 3):
        # Age 2 comes from the month end; ages 3..8 from the next 12th.
        side, j = (0, 0) if age == 2 else (1, age - 3)
        rows = [pair[side] for pair in pairs]
        means[age] = {
            k: mean(
                abs(pct([c["predicted_log"][k][j]]) - pct([c["observed_log"][j]]))
                for c in rows
            )
            if rows
            else None
            for k in ("flat", "half_guard", "joint", "decay")
        }
    return {
        "n": len(pairs),
        "single_month_mae_pp": means,
        "joint_minus_half_guard_pp": {
            k: mean(info[k] for _, _, info in pairs) if pairs else None
            for k in ("month_end", "day_12", "shift", "remove_early", "add_late")
        },
    }
