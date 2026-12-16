"""Use signed order of past moves to distinguish leading and lagging peers."""

from __future__ import annotations

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_transfer import Groups
from .city_triage import select

VOTES = ("leading", "any", "lagging")


def order(signs: np.ndarray) -> np.ndarray:
    # Row j, column i: past j -> later i minus past i -> later j.
    cross = signs[:-1].T @ signs[1:]
    return cross - cross.T


def decide(u: float, warning: bool | None, votes: dict[str, int]) -> dict:
    eligible = direction(u) != 0 and select(u, warning) in ("small", "alert")
    pct = {
        "union": u,
        **{k: -u / 2 if eligible and votes[k] >= 2 else u for k in VOTES},
    }
    return {
        "eligible": eligible,
        "votes": votes,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, groups: Groups, stage: str, prior: dict) -> dict | None:
    at = date.fromisoformat(prior["issued_on"])
    origin = date.fromisoformat(prior["origin"])
    last = add_months(origin.replace(day=1), {"initial": -2, "revision": -1}[stage])
    months = sorted(m for m, (available, _) in cal.items() if available <= at)
    if not months:
        return None
    if (
        months[-1] != last
        or months[0] != min(cal)
        or any(m != add_months(months[0], i) for i, m in enumerate(months))
        or prior["visible_through"] != str(last)[:7]
        or prior["visible_on"] != str(cal[last][0])
        or (at != origin if stage == "initial" else at <= origin or at != cal[last][0])
    ):
        raise ValueError("unmatched lead calendar")
    ready = len(months) >= 37
    cells: dict[str, dict] = {}
    for group in groups.values():
        if len(group) != 4 or len(set(group)) != 4 or set(group).intersection(cells):
            raise ValueError("expected disjoint groups of four")
        x = np.array([[cal[m][1][k] for k in group] for m in months])
        s = np.sign(x - 100).astype(np.int64)
        leads = order(s) if ready else None
        for i, city in enumerate(group):
            c = prior["cities"][city]
            u = c["forecast_pct"]["union"]
            if s[-1, i] != c["forecast_sign"]["latest"]:
                raise ValueError("unmatched current month")
            votes = dict.fromkeys(VOTES, 0)
            history = {}
            if leads is not None:
                for j, peer in enumerate(group):
                    if j == i:
                        continue
                    value = int(leads[j, i])
                    history[peer] = value
                    if s[-1, j] * direction(u) < 0:
                        votes["any"] += 1
                        votes["leading"] += value > 0
                        votes["lagging"] += value < 0
            cells[city] = {
                **decide(u, c["warning"], votes),
                "lead_scores": history if ready else None,
            }
    if cells.keys() != prior["cities"].keys():
        raise ValueError("changed lead universe")
    return {
        "origin": str(origin),
        "issued_on": str(at),
        "visible_through": str(last)[:7],
        "month_pairs": len(months) - 1,
        "cities": cells,
    }


def score(call: dict, prior: dict) -> dict:
    if any(
        call[k] != prior[k] for k in ("origin", "issued_on", "visible_through")
    ) or not (call["issued_on"] < prior["step_ready"] < prior["label_ready"]):
        raise ValueError("unmatched scoring clock")
    cells = {}
    for city, c in call["cities"].items():
        truth = prior["cities"][city]
        cells[city] = {
            **c,
            "observed_pct": truth["observed_pct"],
            "observed_sign": truth["observed_sign"],
            "step_sign": direction(truth["observed_step_pct"]),
        }
    return {
        **call,
        **{k: prior[k] for k in ("label_ready", "target_month", "step_ready")},
        "cities": cells,
    }
