"""Contrast the level and the change of the money-growth gap on the same calls."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar as Prices
from .city_direction import direction
from .city_direction_metrics import scores
from .city_liquidity import BREAKS, Calendar
from .city_paired_study import decision, summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score

CONTROLS = ("T", "S", "W", "D", "H", "K")
PAIRS = (
    tuple(f"L-{k}" for k in ("U", "F", "A", *CONTROLS))
    + ("A-U",)
    + tuple(f"{k}-A" for k in CONTROLS)
)


def level(cal: Calendar, at: date) -> dict:
    last = max((m for m, (day, _, _) in cal.items() if day < at), default=None)
    if last is None:
        return {"month": None, "side": 0, "state": "unseen"}
    info = {"month": str(last)[:7], "side": 0}
    if last < add_months(at.replace(day=1), -2):
        return {**info, "state": "stale"}
    seq = [add_months(last, i) for i in (-2, -1, 0)]
    if not all(m in cal and cal[m][0] < at for m in seq):
        return {**info, "state": "incomplete"}
    if any(str(seq[0])[:7] < b <= str(last)[:7] for b in BREAKS):
        return {**info, "state": "scope_break"}
    total = sum(cal[m][1] for m in seq)
    margin = sum(cal[m][2] for m in seq)
    side = direction(total) if 2 * abs(total) > margin else 0
    return {
        **info,
        "state": "usable" if side else "rounding",
        "available_on": str(max(cal[m][0] for m in seq)),
        "mean_pp": total / 30,
        "radius_pp": margin / 60,
        "side": side,
    }


def rule(side: int, votes: dict, money: int) -> dict:
    s, p, e = (side * votes[k] < 0 for k in "SPE")
    w = side * money < 0
    return {
        "L": s and w,
        "T": s and p and e,
        "S": s,
        "W": w,
        "D": s and p,
        "H": s and w and e,
        "K": s and p and e and w,
    }


def project(w: dict, market: dict, cal: Calendar, previous: dict) -> dict:
    if any(w[k] != market[k] for k in DATES) or set(w["cities"]).intersection(
        (*BASKET, *HOLDOUT_CITIES)
    ):
        raise ValueError("unmatched issue or reserved panel")
    info = level(cal, date.fromisoformat(w["issued_on"]))
    ev = market["evidence"]
    if info["month"] != ev["money"]["month"]:
        raise ValueError("misaligned money release")
    side = market["side"]
    flips = rule(side, ev["sides"], info["side"])
    cells = {}
    for city, c in w["cities"].items():
        pct = {k: c["forecast_pct"][k] for k in "UFA"}
        if c["eligible"] and (
            not side or direction(pct["U"]) != side or pct["U"] != pct["A"]
        ):
            raise ValueError("changed agreement layer")
        for key, amend in flips.items():
            pct[key] = -pct["U"] / 2 if c["eligible"] and amend else pct["A"]
        if pct["T"] != c["forecast_pct"]["T"]:
            raise ValueError("changed three-source control")
        active = side if c["eligible"] and flips["L"] else 0
        cells[city] = {
            "start": bool(active and previous.get(city) != active),
            "forecast_pct": pct,
            "forecast_sign": {k: direction(v) for k, v in pct.items()},
        }
        previous[city] = active
    return {**{k: w[k] for k in DATES}, "level": info, "cities": cells}


def diagnostics(rows: list[dict]) -> dict:
    years: dict[str, list] = defaultdict(list)
    months = []
    for w in rows:
        cells = list(w["cities"].values())
        years[w["origin"][:4]].extend(cells)
        if any(c["forecast_sign"]["L"] != c["forecast_sign"]["A"] for c in cells):
            months.append(w["origin"])
    other = [
        c
        for year, group in years.items()
        if year not in ("2017", "2021")
        for c in group
    ]
    return {
        "months": months,
        "starts": paired(
            [c for g in years.values() for c in g if c["start"]], "L", "A"
        ),
        "annual_net": {year: paired(g, "L", "A")["net"] for year, g in years.items()},
        "other_years": {
            "pairs": {k: paired(other, k, "A") for k in ("L", *CONTROLS)},
            "scores": {k: scores(other, k) for k in ("A", "L")},
            "truth_net": {
                str(y): paired([c for c in other if c["observed_sign"] == y], "L", "A")[
                    "net"
                ]
                for y in (-1, 1)
            },
        },
    }


def evaluate(cal: Calendar, prices: Prices, prior: dict, market: list[dict]) -> dict:
    windows = prior["windows"]
    previous: dict[str, int] = {}
    calls = [
        project(w, m, cal, previous)
        for w, m in zip(windows, market[-len(windows) :], strict=True)
    ]
    rows = [score(prices, x, w) for x, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "diagnostics": diagnostics(rows)}
    for key, start in (("all", 0), ("matched", -156), ("recent", -70)):
        if key not in prior:
            continue
        stats = summarize(rows[start:], PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAT"):
            raise ValueError("changed paired references")
        out[key] = stats
    return out


def checks(panel: dict) -> dict:
    result = decision(panel, "L", CONTROLS)
    stats = panel["initial"]["all"]
    result["years_vs_A"] = all(v["L-A"] >= 0 for v in stats["omit_year"].values())
    result["blocks_vs_A"] = all(
        v["L-A"]["hit_delta_pp"][0] > 0 for v in stats["intervals"].values()
    )
    other = panel["initial"]["diagnostics"]["other_years"]
    a, l = (other["scores"][k] for k in ("A", "L"))
    result["other_years"] = (
        l["hits"] > a["hits"]
        and l["balanced"] >= a["balanced"]
        and l["mae_pp"] <= a["mae_pp"] + EPSILON_PP
        and min(other["truth_net"].values()) >= 0
    )
    return result
