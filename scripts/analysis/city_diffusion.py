"""Separate local size diffusion, the direction experiment and warning-only sizing."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_transfer import Groups, Panel, forecast
from .city_transfer_metrics import CONTROLS


def diffusion(
    bands: dict[str, Calendar], last: date, at: date, city: str
) -> int | None:
    total = 0
    for lag, weight in enumerate((4, 2, 1)):
        month = add_months(last, -lag)
        for band in BANDS:
            report = bands[band].get(month)
            if report is None or report[0] > at:
                return None
            total += weight * direction(report[1][city] - 100)
    return total


def decide(controls: dict, net: int | None) -> dict:
    pct = {k: controls[k] for k in (*CONTROLS, "rescaled")}
    u, b = pct["union"], pct["rescaled"]
    sign = direction(u)
    support = net * sign if net is not None and sign else None
    warning = None if support is None else support <= 7
    pct["candidate"] = -u / 2 if support is not None and support < 0 else u
    pct["shrunk"] = b / 2 if warning else b
    signs = {k: direction(v) for k, v in pct.items()}
    if signs["shrunk"] != sign or signs["rescaled"] != sign:
        raise ValueError("sizing changed coverage or direction")
    return {
        "forecast_pct": pct,
        "forecast_sign": signs,
        "net": net,
        "support": support,
        "warning": warning,
    }


def project(panel: Panel, groups: Groups, stage: str, w: dict) -> dict | None:
    origin = date.fromisoformat(w["origin"])
    first = origin.replace(day=1)
    at = date.fromisoformat(w["issued_on"])
    last = add_months(first, {"initial": -2, "revision": -1}[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (origin == at) != (stage == "initial")
        or w["last_observation"] != str(last)[:7]
        or w["target_month"] != str(add_months(first, 6))[:7]
    ):
        raise ValueError("invalid price calendar")
    prior = forecast(panel, groups, last, at)
    if prior is None:
        return None
    if stage == "revision" and panel[0][last][0] != at:
        raise ValueError("not the first price release")
    cells = {}
    for k, c in prior["cities"].items():
        net = diffusion(panel[1], last, at, k)
        if prior["size_ready"] != (net is not None):
            raise ValueError("inconsistent size window")
        cells[k] = decide(c["forecast_pct"], net)
    return {
        **{
            k: w[k] for k in ("origin", "issued_on", "last_observation", "target_month")
        },
        "cities": cells,
    }


def score(call: dict, prior: dict) -> dict:
    if (
        prior["origin"] != call["origin"]
        or prior["issued_on"] != call["issued_on"]
        or prior["cities"].keys() != call["cities"].keys()
    ):
        raise ValueError("different scoring panel")
    scored = {}
    for k, c in call["cities"].items():
        expected = prior["cities"][k]
        if any(
            c["forecast_pct"][key] != expected["forecast_pct"][key]
            for key in (*CONTROLS, "rescaled")
        ):
            raise ValueError("changed transfer control")
        scored[k] = {
            **c,
            "observed_pct": expected["observed_pct"],
            "observed_sign": expected["observed_sign"],
        }
    return {**call, "label_ready": prior["label_ready"], "cities": scored}
