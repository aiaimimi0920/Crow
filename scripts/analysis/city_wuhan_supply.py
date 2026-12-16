"""Time-gated comparison of residential sales and newly released supply in Wuhan."""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_wuhan_demand import CITY, Sales

Bounds = tuple[int, int]


def area(token: str) -> Bounds:
    """Twice hundredths of m²: one half-step at the reported decimal precision."""
    center = int(Decimal(token) * 2_000_000)
    radius = 10 ** (6 - len(token.partition(".")[2]))
    return center - radius, center + radius


def gap(brief: dict, table: dict) -> dict[str, Bounds]:
    low, high = area(brief["supply"]["area_10k_m2"])
    a, b = area(brief["sales"]["area_10k_m2"])
    c = table["area_hundredths_m2"] * 2
    return {
        "B": (min(a, c) - high, max(b, c) - low),
        "M": (a - high, b - low),
        "N": (c - high, c - low),
    }


def span(briefs: Sales, tables: Sales, at: date, months: list[date]) -> dict:
    scopes = set()
    gaps = []
    days = []
    for m in months:
        if any(m not in data or data[m][0] >= at for data in (briefs, tables)):
            return {"state": "not_public"}
        brief, table = briefs[m][1], tables[m][1]
        if not table["usable"]:
            return {"state": "disputed"}
        if not brief["supply"] or not brief["sales"]:
            return {"state": "missing_field"}
        scopes.add((brief["supply"]["name"], brief["sales"]["name"]))
        gaps.append(gap(brief, table))
        days.extend([briefs[m][0], tables[m][0]])
    if len(scopes) != 1:
        return {"state": "scope_change"}
    bounds = {k: [sum(r[k][i] for r in gaps) for i in (0, 1)] for k in "BMN"}
    return {
        "state": "ready",
        "public_by": str(max(days)),
        "gap_200ths_m2": bounds,
        "sign": {k: int(a > 0) - int(b < 0) for k, (a, b) in bounds.items()},
    }


def signal(briefs: Sales, tables: Sales, at: date, price_month: date) -> dict:
    end = max((m for m, (day, _) in briefs.items() if day < at), default=None)
    if end is None or end < add_months(at.replace(day=1), -2):
        return {"state": "no_recent_brief"}
    months = [add_months(end, -i) for i in range(3)]
    one = span(briefs, tables, at, months[:1])
    three = span(briefs, tables, at, months)
    a, b = one.get("sign", {}), three.get("sign", {})
    signs = {k: a[k] if k in a and a[k] == b.get(k) else 0 for k in "BMN"}
    signs.update({"S": a.get("B", 0), "T": b.get("B", 0)})
    return {
        "state": "recent",
        "end": str(end)[:7],
        "newer": end > price_month,
        "one": one,
        "three": three,
        "sign": signs,
    }


def decide(old: dict, signs: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    for k in "BSTMN":
        pct[k] = -q / 2 if signs.get(k, 0) * direction(q) < 0 else q
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, stage: str, w: dict, briefs: Sales, tables: Sales) -> dict:
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    first = origin.replace(day=1)
    m = add_months(first, -GAP[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (stage == "initial") != (origin == at)
        or w["target_month"] != str(add_months(first, 6))[:7]
        or w["reference_month"] != str(m)[:7]
        or cal[m][0] > at
        or (stage == "revision" and cal[m][0] != at)
        or set(TRAIN_CITIES) != w["cities"].keys()
    ):
        raise ValueError("unexpected forecast schedule or cities")
    info = signal(briefs, tables, at, m)
    cells = {
        k: decide(c["forecast_pct"], info.get("sign", {}) if k == CITY else {})
        for k, c in w["cities"].items()
    }
    return {**{k: w[k] for k in DATES}, "signal": info, "cities": cells}


def diagnostics(rows: list[dict]) -> dict:
    recent = [w["signal"] for w in rows if w["signal"]["state"] == "recent"]
    stats: dict = {
        "recent_brief": len(recent),
        "states": {
            k: dict(Counter(s[k]["state"] for s in recent)) for k in ("one", "three")
        },
    }
    for k in "BSTMN":
        used = [w for w in rows if w["signal"].get("sign", {}).get(k)]
        cells = [w["cities"][CITY] for w in used]
        stats[k] = {
            "newer": sum(w["signal"]["newer"] for w in used),
            "truth": dict(Counter(str(c["observed_sign"]) for c in cells)),
            **paired(cells, k, "Q"),
        }
    return stats


def evaluate(
    cal: Calendar, stage: str, prior: dict, briefs: Sales, tables: Sales
) -> dict:
    windows = prior["windows"]
    calls = [project(cal, stage, w, briefs, tables) for w in windows]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "primary": {}, "wuhan": {}}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        panel = summarize(group, PAIRS)
        if any(panel["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        out["primary"][key] = panel
        local = [{**w, "cities": {CITY: w["cities"][CITY]}} for w in group]
        out["wuhan"][key] = {**summarize(local, PAIRS), "signals": diagnostics(local)}
    return out


def checks(proxy: dict) -> dict:
    gates = {}
    for panel in ("wuhan", "primary"):
        for stage in ("initial", "revision"):
            for key in ("all", "recent"):
                stats = proxy[stage][panel][key]
                b, q = (stats["scores"][k] for k in "BQ")
                name = f"{panel}_{stage}_{key}"
                gates[name] = (
                    b["hits"] >= q["hits"] + int(stage == "initial")
                    and b["directional_n"] == q["directional_n"]
                    and b["balanced"] >= q["balanced"]
                    and b["mae_pp"] <= q["mae_pp"] + EPSILON_PP
                )
                if stage == "initial":
                    gates[name + "_truth"] = all(
                        stats["by_truth"][s]["B-Q"]["net"] >= 0 for s in ("-1", "1")
                    )
                    gates[name + "_years"] = all(
                        v["B-Q"] > 0 for v in stats["omit_year"].values()
                    )
                    gates[name + "_blocks"] = all(
                        v["B-Q"]["hit_delta_pp"][0] > 0
                        for v in stats["intervals"].values()
                    )
    pairs = proxy["initial"]["wuhan"]["all"]["pairs"]
    for k in "TSMN":
        gates["control_" + k] = pairs["B-" + k]["net"] >= int(k in "TS")
    return gates
