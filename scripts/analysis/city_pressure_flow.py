"""Separate household credit flow from the change in the money-growth spread."""

from __future__ import annotations

from datetime import date, timedelta

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_credit import signal
from .city_direction import direction
from .city_direction_metrics import scores
from .city_paired_study import decision, summarize
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score

CONTROLS = ("L", "D", "G", "C", "K")
PAIRS = (
    tuple(f"Q-{k}" for k in ("U", "F", "A", *CONTROLS))
    + ("A-U",)
    + tuple(f"{k}-A" for k in CONTROLS)
)
DISCOVERY = {"2013", "2014", "2017", "2021"}


def opposition(side: int, sales: int, spread: int, flow: int) -> dict:
    s, w, c = (side * x < 0 for x in (sales, spread, flow))
    return {"Q": s and w and c, "L": s and w, "D": s and c, "G": w and c, "C": c}


def project(
    w: dict, prior: dict, market: dict, stage: str, credit: dict, previous: dict
) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    month = origin.replace(day=1)
    if (
        any(w[k] != prior[k] or w[k] != market[k] for k in DATES)
        or origin.day != 12
        or not origin <= at < add_months(month, 1)
        or (stage == "initial") != (origin == at)
        or w["reference_month"] != str(add_months(month, -GAP[stage]))[:7]
        or w["target_month"] != str(add_months(month, 6))[:7]
        or set(w["cities"]).intersection((*BASKET, *HOLDOUT_CITIES))
        or w["cities"].keys() != prior["cities"].keys()
    ):
        raise ValueError("unmatched flow schedule or cities")
    ev = market["evidence"]
    flow = signal(credit, at - timedelta(days=1))
    level = w["level"]
    if (
        flow != ev["credit"]
        or flow["month"] != level["month"]
        or (level["side"] and level["available_on"] >= w["issued_on"])
        or (ev["sides"]["S"] and ev["sales"]["ready_on"] >= w["issued_on"])
    ):
        raise ValueError("changed or late financial evidence")
    side = market["side"]
    votes = (ev["sides"]["S"], level["side"], flow["sign"])
    flips = opposition(side, *votes)
    cities = {}
    for k, cell in w["cities"].items():
        old = cell["forecast_pct"]
        original = prior["cities"][k]
        eligible = original["eligible"]
        u = old["U"]
        if any(old[j] != original["forecast_pct"][j] for j in "UFA") or (
            eligible and (not side or direction(u) != side or u != old["A"])
        ):
            raise ValueError("changed agreement layer")
        pct = {j: old[j] for j in "UFAK"}
        for key, flip in flips.items():
            pct[key] = -u / 2 if eligible and flip else old["A"]
        if pct["L"] != old["L"]:
            raise ValueError("changed level control")
        active = side if eligible and flips["Q"] else 0
        cities[k] = {
            "start": bool(active and previous.get(k) != active),
            "forecast_pct": pct,
            "forecast_sign": {j: direction(v) for j, v in pct.items()},
        }
        previous[k] = active
    return {
        **{k: w[k] for k in DATES},
        "votes": dict(zip("SWC", votes, strict=True)),
        "credit": flow,
        "cities": cities,
    }


def diagnostics(rows: list[dict]) -> dict:
    months = {}
    other, starts = [], []
    for w in rows:
        cells = list(w["cities"].values())
        changed = [
            c for c in cells if c["forecast_sign"]["A"] != c["forecast_sign"]["Q"]
        ]
        if changed:
            months[w["origin"]] = paired(changed, "Q", "A")
        starts.extend(c for c in cells if c["start"])
        if w["origin"][:4] not in DISCOVERY:
            other.extend(cells)
    return {
        "months": months,
        "starts": paired(starts, "Q", "A"),
        "other_years": {
            "n": len(other),
            "scores": {k: scores(other, k) for k in ("A", "Q")},
            "truth_net": {
                str(y): paired([c for c in other if c["observed_sign"] == y], "Q", "A")[
                    "net"
                ]
                for y in (-1, 1)
            },
        },
    }


def evaluate(
    prices: Calendar, panel: dict, prior: list, market: list, stage: str, credit: dict
) -> dict:
    windows = panel["windows"]
    previous: dict[str, int] = {}
    calls = []
    for w, p, m in zip(windows, prior, market[-len(windows) :], strict=True):
        if calls and add_months(
            date.fromisoformat(calls[-1]["origin"]), 1
        ) != date.fromisoformat(w["origin"]):
            raise ValueError("interrupted flow calendar")
        calls.append(project(w, p, m, stage, credit, previous))
    rows = [score(prices, x, w) for x, w in zip(calls, windows, strict=True)]
    out = {"windows": rows, "diagnostics": diagnostics(rows)}
    for key, start in (("all", 0), ("matched", -156), ("recent", -70)):
        if key not in panel:
            continue
        stats = summarize(rows[start:], PAIRS)
        if any(stats["scores"][k] != panel[key]["scores"][k] for k in "UFALK"):
            raise ValueError("changed comparison scores")
        out[key] = stats
    return out


def checks(panel: dict) -> dict:
    result = decision(panel, "Q", CONTROLS)
    stats = panel["initial"]["all"]
    result["years_vs_A"] = all(v["Q-A"] >= 0 for v in stats["omit_year"].values())
    result["blocks_vs_A"] = all(
        v["Q-A"]["hit_delta_pp"][0] > 0 for v in stats["intervals"].values()
    )
    other = panel["initial"]["diagnostics"]["other_years"]
    a, q = (other["scores"][k] for k in ("A", "Q"))
    result["other_years"] = (
        q["hits"] > a["hits"]
        and q["balanced"] >= a["balanced"]
        and q["mae_pp"] <= a["mae_pp"] + EPSILON_PP
        and min(other["truth_net"].values()) >= 0
    )
    return result
