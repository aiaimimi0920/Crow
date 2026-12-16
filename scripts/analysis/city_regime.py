"""No-fit city regime votes on six published cross-sections, newest first."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import expm1, fsum, isclose, log, log1p
from statistics import mean, median

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_candidates import ZERO_LOG, evaluate
from .city_market import LOOKBACK
from .city_rolling import EPSILON_PP, HORIZON, Bulletin

POLICIES = ("half_guard", "local_only", "peer_only", "joint")
STATES = ("continue", "slow", "reverse", "uncertain", "flat")
DECISIVE = STATES[:3]


def _vote(speed: float, drift: float) -> int:
    gap = (speed if drift > 0 else -speed) - abs(drift) / 2
    return 0 if abs(gap) <= ZERO_LOG else (1 if gap > 0 else -1)


def signal(moves: dict[str, list[float]], city: str) -> dict:
    """Log changes only. Neither labels nor earlier backtest performance are inputs."""
    if set(moves) != set(TRAIN_CITIES) or any(
        len(m) != LOOKBACK for m in moves.values()
    ):
        raise ValueError("expected six monthly changes in all four training cities")
    own = moves[city]
    drift = median(own)
    short = fsum(own[:2])
    local = mean(own[:3])
    peers = median(mean(v[:3]) for k, v in moves.items() if k != city)
    a = b = 0
    if abs(drift) <= ZERO_LOG:
        state = "flat"
    elif abs(short) > ZERO_LOG and short * drift < 0:
        state = "reverse"
    else:
        a, b = _vote(local, drift), _vote(peers, drift)
        state = {1: "continue", -1: "slow", 0: "uncertain"}[a if a == b else 0]
    votes = {
        "half_guard": 0,
        "local_only": a,
        "peer_only": b,
        "joint": a if a == b else 0,
    }
    weights = {
        k: 0.0 if state in ("flat", "reverse") else 0.5 + 0.25 * v
        for k, v in votes.items()
    }
    return {
        "state": state,
        "median_log": drift,
        "recent_two_log": short,
        "local_speed": local,
        "peer_speed": peers,
        "local_vote": a,
        "peer_vote": b,
        "weight": weights["joint"],
        "scenario_pct": {
            k: 100 * expm1(HORIZON * drift * v) for k, v in weights.items()
        },
    }


def outcome(drift: float, observed: float) -> str | None:
    if abs(drift) <= ZERO_LOG:
        return None
    along = log1p(observed / 100) * (1 if drift > 0 else -1)
    if along < -ZERO_LOG:
        return "reverse"
    return "continue" if along >= HORIZON * abs(drift) / 2 - ZERO_LOG else "slow"


def classify(records: list[Bulletin], baseline: dict) -> list[dict]:
    # evaluate checks the clock and every month used in each feature window.
    windows = evaluate(records, baseline)
    index = {b.release.month: b.release.indices for b in records}
    for w in windows:
        if "cities" not in w:
            continue
        w.pop("choice_origins")
        last = date.fromisoformat(w["last_observation"] + "-01")
        months = [add_months(last, -i) for i in range(LOOKBACK)]
        moves = {k: [log(index[m][k] / 100) for m in months] for k in TRAIN_CITIES}
        cells = {k: signal(moves, k) for k in TRAIN_CITIES}
        for city, c in cells.items():
            previous = w["cities"][city]
            estimates = c["scenario_pct"]
            reference = previous["scenario_pct"]["half_guard"]
            if not isclose(
                reference, estimates["half_guard"], abs_tol=EPSILON_PP, rel_tol=0
            ):
                raise ValueError("guarded baseline changed")
            estimates["half_guard"] = reference
            y = previous["observed_pct"]
            c["observed_pct"] = y
            c["outcome"] = outcome(c["median_log"], y) if y is not None else None
            c["errors_pp"] = (
                {k: abs(x - y) for k, x in estimates.items()} if y is not None else None
            )
        w["cities"] = cells
    return windows


def _metrics(cells: list[dict]) -> dict:
    delta = [c["errors_pp"]["joint"] - c["errors_pp"]["half_guard"] for c in cells]
    better = sum(x < -EPSILON_PP for x in delta)
    worse = sum(x > EPSILON_PP for x in delta)
    return {
        "n": len(cells),
        "mae_pp": {
            k: mean(c["errors_pp"][k] for c in cells) if cells else None
            for k in POLICIES
        },
        "delta_pp": mean(delta) if delta else None,
        "better": better,
        "worse": worse,
        "ties": len(cells) - better - worse,
        "outcomes": dict(Counter(c["outcome"] or "no_direction" for c in cells)),
    }


def summarize(windows: list[dict]) -> dict:
    pairs = [w for w in windows if w["status"] == "paired"]
    all_cells = [c for w in pairs for c in w["cities"].values()]
    changed = [c for c in all_cells if c["state"] in ("continue", "slow")]
    calls = [c for c in all_cells if c["state"] in DECISIVE]
    years = sorted({w["origin"][:4] for w in pairs})
    return {
        "origin_counts": dict(Counter(w["status"] for w in windows)),
        "overall": _metrics(all_cells),
        "adjusted_only": _metrics(changed),
        "classification": {
            "n": len(calls),
            "correct": sum(c["state"] == c["outcome"] for c in calls),
            "always_continue_correct": sum(c["outcome"] == "continue" for c in calls),
        },
        "by_state": {
            s: _metrics([c for c in all_cells if c["state"] == s]) for s in STATES
        },
        "by_city": {
            city: _metrics([w["cities"][city] for w in pairs]) for city in TRAIN_CITIES
        },
        "phases": {
            f"{i:02d}/{i + HORIZON:02d}": _metrics(
                [
                    c
                    for w in pairs
                    if (int(w["origin"][5:7]) - i) % HORIZON == 0
                    for c in w["cities"].values()
                ]
            )
            for i in range(1, HORIZON + 1)
        },
        "excluding_origin_year": {
            year: _metrics(
                [
                    c
                    for w in pairs
                    if w["origin"][:4] != year
                    for c in w["cities"].values()
                ]
            )["delta_pp"]
            for year in years
        },
    }


def period(w: dict) -> str:
    if w["target_month"] <= "2017-07":
        return "earlier_only"
    return "boundary" if w["origin"][:7] < "2018-03" else "reviewed"
