"""One intervention per price release, and post-hoc accounting of displaced months."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_pmi import poll
from .city_pmi_local import project
from .run_city_early_cross import cold

STAGES = ("initial", "revision")


def prices(cal: dict, m: date, k: str, count: int, at: str | None = None) -> list[int]:
    rows = [cal[add_months(m, j)] for j in range(1 - count, 1)]
    if at is not None and any(r["public_by_day"] > at for r in rows):
        raise ValueError("unpublished price signal")
    return [r["ticks"][k][0] for r in rows]


def local_panel(schedules: dict, cal: dict) -> dict:
    keys = cal[min(cal)]["ticks"].keys()
    if keys & set(HOLDOUT_CITIES):
        raise ValueError("reserved city")
    result = {}
    for stage in STAGES:
        windows = []
        for w in schedules[stage]["windows"][-156:]:
            t = date.fromisoformat(w["origin"]).replace(day=1)
            m = date.fromisoformat(w["reference_month"] + "-01")
            end = add_months(t, 6)
            if (
                str(end)[:7] != w["target_month"]
                or cal[end]["public_by_day"] != w["label_ready"]
            ):
                raise ValueError("target clock drift")
            forecasts = {k: cold(prices(cal, m, k, 3, w["issued_on"])) for k in keys}
            cities = {}
            for k, n in forecasts.items():
                y = (prod(prices(cal, end, k, 6)) - 10**18) / 10**16
                cities[k] = {
                    "forecast_pct": {"N": n, "U": n},
                    "observed_pct": y,
                    "observed_sign": direction(y),
                }
            windows.append(
                {
                    **{
                        j: w[j]
                        for j in (
                            "origin",
                            "reference_month",
                            "issued_on",
                            "target_month",
                            "label_ready",
                        )
                    },
                    "cities": cities,
                }
            )
        result[stage] = {"windows": windows}
    return {"primary": result}


def calls(
    n: float, local: bool, active: bool, stage: str, previous: dict | None
) -> dict:
    affected = active and local
    prior = previous if stage == "initial" else None
    repeat = prior and prior["decision"] == direction(n)
    old = prior and prior["active"]
    return {
        "N": n,
        "D": -n / 2 if affected else n,
        "B": -n / 2 if affected and not repeat else n,
        "O": -n / 2 if affected and not old else n,
        "onlyUpdate": -n / 2 if affected and stage == "revision" else n,
    }


def replay(proxy: dict, cal: dict, data: dict) -> dict:
    projections = {}
    turns = {}
    for s in STAGES:
        projections[s], events = project(proxy, s, data, cal)
        turns[s] = {(e["origin"], e["city"]): e["features"]["slope"] for e in events}
    schedules = {
        s: {w["origin"]: w for w in proxy["primary"][s]["windows"]} for s in STAGES
    }
    panels = {
        s: [{w["origin"]: w for w in panel[s]["windows"]} for panel in proxy.values()]
        for s in STAGES
    }
    indexes = {s: {} for s in STAGES}
    previous = {}
    for t in schedules["initial"]:
        for stage in STAGES:
            row = schedules[stage][t]
            info = poll(data, t, row["issued_on"])
            now = info["now"]
            visible = bool(now and now["visible"])
            active = bool(info["votes"]["B"])
            indexes[stage][t] = {
                "visible": visible,
                "active": active,
                "cities": {},
                "issued_on": row["issued_on"],
                "reference_month": row["reference_month"],
            }
            batch = indexes[stage][t]["cities"]
            for panel in panels[stage]:
                if t not in panel:
                    continue
                actual = panel[t]
                if any(
                    actual[j] != row[j]
                    for j in ("origin", "issued_on", "reference_month")
                ):
                    raise ValueError("unmatched release dates")
                for k in actual["cities"]:
                    c = projections[stage][t, k]
                    n = c["forecast_pct"]["N"]
                    local = c["forecast_sign"]["L"] != c["forecast_sign"]["N"]
                    prior = previous.get(k) if stage == "initial" else None
                    if prior and (
                        prior["issued_on"] >= row["issued_on"]
                        or prior["reference_month"] != row["reference_month"]
                    ):
                        raise ValueError("invalid previous release")
                    p = calls(n, local, active, stage, prior)
                    if p["D"] != c["forecast_pct"]["H"]:
                        raise ValueError("warning drift")
                    if stage == "revision":
                        previous[k] = {
                            "issued_on": row["issued_on"],
                            "reference_month": row["reference_month"],
                            "active": active,
                            "decision": direction(n) if p["D"] != n else 0,
                        }
                    p["U"] = c["forecast_pct"]["U"]
                    batch[k] = {
                        **c,
                        "forecast_pct": p,
                        "forecast_sign": {a: direction(q) for a, q in p.items()},
                        "local": local,
                        "turn_slope": turns[stage].get((t, k)),
                    }
    return indexes


def edge(cal: dict, t: str, k: str, before: dict, after: dict) -> dict:
    end = add_months(date.fromisoformat(t).replace(day=1), 7)
    values = prices(cal, end, k, 7)
    shared = prod(values[1:-1])
    y0 = (shared * values[0] - 10**18) / 10**16
    y1 = (shared * values[-1] - 10**18) / 10**16
    if (
        abs(y0 - before["observed_pct"]) > 1e-7
        or abs(y1 - after["observed_pct"]) > 1e-7
    ):
        raise ValueError("shifted target mismatch")
    return {
        "origin": t,
        "city": k,
        "out_tick": values[0],
        "in_tick": values[-1],
        "shared_pct": (shared - 10**15) / 10**13,
        "before_pct": y0,
        "after_pct": y1,
    }


def matched(indexes: dict, cal: dict) -> dict:
    overlap = []
    changes = []
    groups = {}
    links = Counter()
    for t, x in indexes["revision"].items():
        next_t = str(add_months(date.fromisoformat(t), 1))
        if next_t not in indexes["initial"]:
            continue
        y = indexes["initial"][next_t]
        if (
            x["reference_month"] != y["reference_month"]
            or x["issued_on"] >= y["issued_on"]
        ):
            raise ValueError("unmatched adjacent releases")
        for k, a in x["cities"].items():
            b = y["cities"][k]
            u, v = a["forecast_sign"]["N"], b["forecast_sign"]["N"]
            first = a["forecast_sign"]["D"] != u
            second = b["forecast_sign"]["D"] != v
            same = u == v
            if first or second:
                key = "both" if first and second else "revision" if first else "initial"
                links[key] += 1
                changes.append(
                    {
                        "origin": t,
                        "next": next_t,
                        "city": k,
                        "reference_month": x["reference_month"],
                        "signals": [
                            {
                                "issued_on": w["issued_on"],
                                "sign": s,
                                "turn_slope": c["turn_slope"],
                                "visible": w["visible"],
                                "consensus": w["active"],
                                "delayed": flag,
                            }
                            for w, c, s, flag in [(x, a, u, first), (y, b, v, second)]
                        ],
                    }
                )
                for c, s, label in [(a, u, "revision"), (b, v, "initial")]:
                    if c["forecast_sign"]["D"] != s:
                        links[key + "_" + label + "_net"] += int(
                            c["observed_sign"] == -s
                        ) - int(c["observed_sign"] == s)
            if first and second and same:
                overlap.append({**edge(cal, t, k, a, b), "new_sign": u})
            if not (
                x["visible"] and y["visible"] and a["local"] and b["local"] and same
            ):
                continue
            code = f"{int(x['active'])}{int(y['active'])}"
            g = groups.setdefault(code, Counter())
            g["n"] += 1
            g["truth_changes"] += int(a["observed_sign"] != b["observed_sign"])
            for c, label in [(a, "revision"), (b, "initial")]:
                g[label + "_if_delayed"] += int(c["observed_sign"] == -u) - int(
                    c["observed_sign"] == u
                )
    return {
        "links": dict(links),
        "eligible": groups,
        "repeat": overlap,
        "events": changes,
    }
