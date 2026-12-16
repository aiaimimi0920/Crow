"""External-city replication of the locked Beijing M contrast."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_beijing_credit import CUTS, Series, decide, local
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_credit import signal
from .city_direction import direction
from .city_paired_study import summarize
from .city_relative import GAP
from .city_rolling import EPSILON_PP
from .city_size_vote import change
from .city_turn_gate import score

CITY = "厦门"
PAIRS = tuple(f"M-{k}" for k in "UFAQBTSNX") + tuple(f"{k}-Q" for k in "BTSNX")


def evidence(
    prices: Calendar, ref: Calendar, loans: Series, national: Series, m: date, at: date
) -> dict:
    # The Beijing-only cut must remain outside the Xiamen replay.
    if any(month >= CUTS[-1] and day < at for month, (day, _) in loans.items()):
        raise ValueError("review city-specific cuts before extending Xiamen")
    x = local(loans, at)
    if not x["sign"]:
        return {"local": x, "state": x["state"]}
    e = date.fromisoformat(x["month"] + "-01")
    info: dict = {"local": x, "lead_months": (e.year - m.year) * 12 + e.month - m.month}
    if e not in national or national[e][0] >= at:
        return {**info, "state": "national_unreleased"}
    china = signal(
        {k: v for k, v in national.items() if k <= e}, at - timedelta(days=1)
    )
    if china["month"] != x["month"]:
        raise ValueError("unmatched credit endpoints")
    info["national"] = china
    if not china["sign"]:
        return {**info, "state": "national_" + china["state"]}
    for cal in (prices, ref):
        for i in range(3):
            day = add_months(m, -i)
            if day not in cal or cal[day][0] > at:
                return {**info, "state": "price_unavailable"}
    spread = change(prices, m, 3, CITY) - median(change(ref, m, 3, k) for k in BASKET)
    return {**info, "state": "ready", "spread_pp": spread}


def call(old: dict, info: dict | None) -> dict:
    cell = decide(old, info)
    q = old["Q"]
    flip = (
        info
        and info["state"] == "ready"
        and direction(info["spread_pp"]) * direction(q) < 0
    )
    x = -q / 2 if flip else q
    cell["forecast_pct"]["X"] = x
    cell["forecast_sign"]["X"] = direction(x)
    return cell


def project(
    prices: Calendar,
    ref: Calendar,
    loans: Series,
    national: Series,
    stage: str,
    w: dict,
) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    first = origin.replace(day=1)
    m = add_months(first, -GAP[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (at == origin) != (stage == "initial")
        or str(m)[:7] != w["reference_month"]
        or prices[m][0] > at
        or (stage == "revision" and prices[m][0] != at)
        or w["target_month"] != str(add_months(first, 6))[:7]
        or len(w["cities"]) != 12
        or CITY not in w["cities"]
    ):
        raise ValueError("changed Xiamen schedule or panel")
    info = evidence(prices, ref, loans, national, m, at)
    return {
        **{k: w[k] for k in DATES},
        "signal": info,
        "cities": {
            c: call(x["forecast_pct"], info if c == CITY else None)
            for c, x in w["cities"].items()
        },
    }


def diagnostics(rows: list[dict]) -> dict:
    previous = 0
    starts = []
    states: Counter[str] = Counter()
    for w in rows:
        states[w["signal"]["state"]] += 1
        c = w["cities"][CITY]
        s = c["forecast_sign"]
        side = s["M"] if s["M"] != s["Q"] else 0
        if side and side != previous:
            starts.append(
                {"origin": w["origin"], "side": side, "hit": side == c["observed_sign"]}
            )
        previous = side
    return {"states": dict(states), "first_changes": starts}


def evaluate(
    prices: Calendar,
    ref: Calendar,
    loans: Series,
    national: Series,
    stage: str,
    prior: dict,
) -> dict:
    windows = prior["windows"]
    calls = [project(prices, ref, loans, national, stage, w) for w in windows]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {
        "windows": rows,
        "external": {},
        "xiamen": {},
        "diagnostics": diagnostics(rows),
    }
    for key, group in (("all", rows), ("recent", rows[-70:])):
        panel = summarize(group, PAIRS)
        if any(panel["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed external scores")
        out["external"][key] = panel
        city = [{**w, "cities": {CITY: w["cities"][CITY]}} for w in group]
        out["xiamen"][key] = summarize(city, PAIRS)
    return out


def checks(proxy: dict, article: dict) -> dict:
    gates = {}
    for panel in ("xiamen", "external"):
        for stage in ("initial", "revision"):
            for period in ("all", "recent"):
                name = f"{panel}_{stage}_{period}"
                stats = proxy[stage][panel][period]
                x, q = (stats["scores"][k] for k in "MQ")
                gates[name] = (
                    x["hits"] >= q["hits"] + int(stage == "initial")
                    and x["directional_n"] == q["directional_n"]
                    and x["balanced"] >= q["balanced"]
                    and x["mae_pp"] <= q["mae_pp"] + EPSILON_PP
                )
                if stage == "initial":
                    gates[name + "_truth"] = all(
                        stats["by_truth"][s]["M-Q"]["net"] >= 0 for s in ("-1", "1")
                    )
                    gates[name + "_years"] = all(
                        v["M-Q"] > 0 for v in stats["omit_year"].values()
                    )
                    gates[name + "_blocks"] = all(
                        v["M-Q"]["hit_delta_pp"][0] > 0
                        for v in stats["intervals"].values()
                    )
    pairs = proxy["initial"]["xiamen"]["all"]["pairs"]
    for k in "SXB":
        gates["control_" + k] = pairs["M-" + k]["net"] >= int(k != "B")
    gates["article_only"] = (
        article["initial"]["xiamen"]["all"]["pairs"]["M-Q"]["net"] > 0
    )
    return gates
