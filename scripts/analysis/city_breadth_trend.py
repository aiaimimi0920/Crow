"""Market breadth level plus one quarter of change, before any outcome is scored."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, votes
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import summarize
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_size_vote import change
from .city_timing import decide as baseline

CONTROLS = ("S", "J", "D")
KEYS = ("A", "T", *CONTROLS)
PAIRS = tuple(f"T-{k}" for k in ("U", "F", "A", *CONTROLS)) + tuple(
    f"{k}-U" for k in ("A", *CONTROLS)
)
DATES = ("origin", "issued_on", "reference_month", "target_month")


def signals(ref: Calendar, w: dict, stage: str) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    last = add_months(base, -GAP[stage])
    latest = votes(ref, last, at)
    if (
        origin.day != 12
        or not origin <= at < add_months(base, 1)
        or (stage == "initial") != (origin == at)
        or w["target_month"] != str(add_months(base, 6))[:7]
        or w["reference_month"] != str(last)[:7]
        or w["basket"] != latest
        or (
            last in ref and (not latest or (stage == "revision" and ref[last][0] != at))
        )
    ):
        raise ValueError("unmatched reference clock or basket")
    net = []
    for lag in range(6):
        b = votes(ref, add_months(last, -lag), at)
        if b is None:
            break
        net.append(b["up"] - b["down"])
    x = net[0] if net else 0
    triple = dict.fromkeys(KEYS, 3 * x)
    if len(net) == 6:
        r, p = sum(net[:3]), sum(net[3:])
        triple.update(T=3 * x + r - p, S=r, J=2 * r - p, D=r - p)
    return {
        **{k: w[k] for k in DATES},
        "net": net,
        "triple": triple,
        "side": {k: direction(v) for k, v in triple.items()},
    }


def market_outcome(ref: Calendar, call: dict) -> dict:
    target = date.fromisoformat(call["target_month"] + "-01")
    months = [add_months(target, -i) for i in range(6)]
    if any(
        ref[m][0].replace(day=1) != add_months(m, 1) or ref[m][1].keys() != set(BASKET)
        for m in months
    ):
        raise ValueError("unmatched market outcome")
    values = [direction(change(ref, target, 6, k)) for k in BASKET]
    return {
        **call,
        "label_ready": str(max(ref[m][0] for m in months)),
        "up": values.count(1),
        "down": values.count(-1),
        "observed_sign": direction(sum(values)),
    }


def market_scores(rows: list[dict]) -> dict:
    def matched(group: list[dict]) -> dict:
        def correct(w: dict, k: str) -> bool:
            return w["observed_sign"] == w["side"][k]

        return {
            "n": len(group),
            "hits": {k: sum(correct(w, k) for w in group) for k in KEYS},
            "directional_n": {k: sum(bool(w["side"][k]) for w in group) for k in KEYS},
            "gained": sum(correct(w, "T") and not correct(w, "A") for w in group),
            "lost": sum(correct(w, "A") and not correct(w, "T") for w in group),
        }

    complete = [w for w in rows if len(w["net"]) == 6]
    return {
        "all": matched(complete),
        "opposite": matched(
            [w for w in complete if w["observed_sign"] * w["side"]["A"] < 0]
        ),
        "other": matched(
            [w for w in complete if w["observed_sign"] * w["side"]["A"] >= 0]
        ),
    }


def decide(prior: dict, side: dict, basket: dict | None) -> dict:
    old = prior["forecast_pct"]
    u = old["U"]
    risk = prior["high_risk"]
    pct = {"U": u, "F": old["F"]}
    for k in KEYS:
        pct[k] = -u / 2 if risk and direction(u) * side[k] < 0 else u
    if (
        pct["A"] != old["A"]
        or pct["F"] != baseline(u, risk, basket, False)["forecast_pct"]["F"]
    ):
        raise ValueError("changed reference decision")
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(w: dict, call: dict) -> dict:
    if any(w[k] != call[k] for k in DATES) or set(w["cities"]).intersection(
        (*BASKET, *HOLDOUT_CITIES)
    ):
        raise ValueError("unmatched decision or reserved city")
    return {
        **{k: w[k] for k in DATES},
        "cities": {
            k: decide(c, call["side"], w["basket"]) for k, c in w["cities"].items()
        },
    }


def summary(rows: list[dict]) -> dict:
    cells = [c for w in rows for c in w["cities"].values()]
    added: list[dict] = []
    cancelled: list[dict] = []
    for c in cells:
        pct = c["forecast_pct"]
        if pct["T"] != pct["A"]:
            (added if pct["A"] == pct["U"] else cancelled).append(c)
    return {
        **summarize(rows, PAIRS),
        "added": paired(added, "T", "A"),
        "cancelled": paired(cancelled, "T", "A"),
    }


def evaluate(prior: dict, market: list[dict], primary: bool) -> dict:
    windows = prior["windows"]
    calendar = market if primary else market[-156:]
    rows = [project(w, call) for w, call in zip(windows, calendar, strict=True)]
    for row, w in zip(rows, windows, strict=True):
        row["label_ready"] = w["label_ready"]
        for k, c in row["cities"].items():
            c.update({v: w["cities"][k][v] for v in ("observed_pct", "observed_sign")})
    result: dict = {"windows": rows}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key == "matched" and not primary:
            continue
        stats = summary(group)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in ("U", "F", "A")):
            raise ValueError("changed timing baselines")
        result[key] = stats
    return result
