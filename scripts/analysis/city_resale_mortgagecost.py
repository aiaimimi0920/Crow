"""Point-in-time mortgage repricing, evaluated on frozen relay opportunities."""

import csv
from collections import Counter
from datetime import date
from decimal import Decimal
from io import StringIO
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_resale_flatrelay import stress
from .city_resale_mortgagecost_source import QUARTERS
from .city_reversal_metrics import paired

ARMS = "MYACVR"


def register(raw):
    records = csv.DictReader(StringIO(raw.decode()))
    cal = {}
    for q, r in zip(QUARTERS, records, strict=True):
        if q != r["quarter"]:
            raise ValueError("different rate series")
        if q == "2010Q2":
            if r["rate_pct"] or r["pdf_sha256"]:
                raise ValueError("review recovered quarter")
            continue
        m = date(int(q[:4]), int(q[-1]) * 3, 1)
        v = Decimal(r["rate_pct"])
        if not (v > 0 and v.as_tuple().exponent == -2):
            raise ValueError("unexpected precision")
        if not (
            str(m)
            < r["published"]
            <= r["relaxed"]
            <= r["strict"]
            <= r["retrieved"][:10]
        ):
            raise ValueError("different rate clock")
        cal[m] = {**r, "bp": int(100 * v)}
    return cal


def snapshot(cal, origin, issued, clock):
    t = date.fromisoformat(origin).replace(day=1)
    months = [m for m, r in cal.items() if r[clock] < issued]
    if not months or max(months) < add_months(t, -5):
        return None
    m = max(months)
    if m >= t:
        raise ValueError("unexpected future rate")
    row = cal[m]
    info = {"quarter": row["quarter"], "bp": row["bp"], "by": row[clock]}
    for key, lag in (("prior", 3), ("year", 12)):
        r = cal.get(add_months(m, -lag))
        info[key] = (
            {"quarter": r["quarter"], "bp": r["bp"], "by": r[clock]}
            if r and r[clock] < issued
            else None
        )
    return info


def change(info, key, point=False):
    if not info or not info[key]:
        return 0
    diff = info["bp"] - info[key]["bp"]
    return direction(diff) if point or abs(diff) > 1 else 0


def predict(original, proposal, strict, relaxed):
    s = direction(original)
    p = direction(proposal)
    if not s or proposal not in (original, -original / 2):
        raise ValueError("unknown original action")
    q = change(strict, "prior") == s
    y = change(strict, "year") == s
    keep = {
        "M": q,
        "Y": y,
        "A": q and y,
        "C": change(strict, "prior", True) == s,
        "V": change(relaxed, "prior") == s,
    }
    calls = {k: proposal if v else original for k, v in keep.items()}
    calls.update(L=original, P=proposal, R=-original / 2 if q else original)
    if not p or not all(direction(v) for v in calls.values()):
        raise ValueError("coverage changed")
    return calls


def replay(rows, cal):
    out = []
    clocks = {}
    for r in rows:
        t, at = r["origin"], r["issued_on"]
        if t not in clocks:
            clocks[t] = at, [snapshot(cal, t, at, key) for key in ("strict", "relaxed")]
        day, info = clocks[t]
        if day != at or r["evidence"]["local"] > 0:
            raise ValueError("invalid eligibility")
        f = r["forecast_pct"]
        calls = predict(f["L"], f["P"], *info)
        out.append(
            {
                **{
                    k: r[k]
                    for k in (
                        "city",
                        "origin",
                        "issued_on",
                        "observed_pct",
                        "observed_sign",
                    )
                },
                "forecast_pct": calls,
                "forecast_sign": {k: direction(v) for k, v in calls.items()},
                "strict": info[0],
                "relaxed": info[1],
                "evidence": r["evidence"],
            }
        )
    return out


def totals(rows, arm, n):
    moves = [r for r in rows if r["forecast_sign"][arm] != r["forecast_sign"]["L"]]
    result = paired(moves, arm, "L")
    result["mae_delta_all_pp"] = fsum(error(c, arm) - error(c, "L") for c in moves) / n
    result["origins"] = len({c["origin"] for c in moves})
    return result


def pressure(rows):
    changes = []
    effects: Counter[str] = Counter()
    for c in rows:
        if c["forecast_sign"]["L"] == c["forecast_sign"]["M"]:
            continue
        if c["forecast_pct"]["P"] != c["forecast_pct"]["M"]:
            raise ValueError("M outside P")
        changes.append(c)
        v = int(hit(c, "M")) - int(hit(c, "L"))
        info = c["strict"]
        for report in (info, info["prior"]):
            effects[report["quarter"]] += v
    return {
        **stress(changes),
        "input_net": dict(effects),
        "without_report": paired(changes, "M", "L")["net"]
        - max([0, *effects.values()]),
    }


def summary(rows, old):
    n = old["n"]
    baseline = old["scores"]["L"]
    stats = {a: totals(rows, a, n) for a in "P" + ARMS}
    prior = old["pairs"]["P"]
    if (
        any(stats["P"][k] != prior[k] for k in ("gained", "lost", "net"))
        or abs(stats["P"]["mae_delta_all_pp"] - prior["mae_delta_pp"]) > 1e-12
    ):
        raise ValueError("different relay control")
    return {
        "n": n,
        "eligible": len(rows),
        "directional_n": baseline["directional_n"],
        "L": baseline,
        "M_hits": baseline["hits"] + stats["M"]["net"],
        "M_mae_pp": baseline["mae_pp"] + stats["M"]["mae_delta_all_pp"],
        "pairs": stats,
        "stress": pressure(rows),
    }


def study(old, cal, recent):
    rows = replay(old["ledger"], cal)
    out = {"all": summary(rows, old["all"]), "ledger": rows}
    if "recent" in old:
        out["recent"] = summary(
            [r for r in rows if r["origin"] >= recent], old["recent"]
        )
    return out


def passes(z, core):
    stats = z["all"]
    p = stats["pairs"]
    h = stats["stress"]
    good = p["M"]["net"] > 0 and p["M"]["mae_delta_all_pp"] <= 0
    if core:
        good &= (
            p["M"]["net"] > max(p["P"]["net"], p["R"]["net"])
            and min(
                h["spaced"]["net"],
                h["without_one"],
                h["without_bj"]["net"],
                h["without_report"],
            )
            > 0
            and z["recent"]["pairs"]["M"]["net"] > 0
        )
    return good
