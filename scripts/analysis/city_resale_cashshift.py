"""Require distinct consecutive reports and robust local deceleration."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_firmflow import snapshot, stress
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_provinceflow import PROVINCE
from .city_resale_yearmean import update


def pressure(info):
    return (
        info["state"] == "ok"
        and info["saving"]
        and info["slowing"]
        and info["expanding"]
    )


def pair(book, origin, issued, frozen):
    now = snapshot(book, origin, issued)
    if now != frozen:
        raise ValueError("different current report")
    if now["state"] != "ok":
        return {"latest": False, "both": False}
    end = date.fromisoformat(now["month"] + "-01")
    # Anchor at the report month, not the last forecast origin.
    before = snapshot(book, str(end), issued)
    if before.get("month") != str(add_months(end, -1))[:7]:
        raise ValueError("missing previous report in a valid window")
    latest = pressure(now)
    return {"latest": latest, "both": latest and pressure(before), "prior": before}


def weaker(ticks):
    if len(ticks) != 6:
        raise ValueError("expected two quarters")
    return prod(2 * v + 1 for v in ticks[3:]) < prod(2 * v - 1 for v in ticks[:3])


def flags(old, bull, pair_info, ticks):
    latest = bull and pair_info["latest"]
    both = latest and pair_info["both"]
    local = latest and weaker(ticks)
    main = both and local
    return "".join(
        a
        for a, f in zip("PABCD", (old or main, old, main, both, local), strict=True)
        if f
    )


def replay(seq, cal, prices, books, lag):
    tape = []
    for w in seq:
        end = history(cal, w, lag)[-1]
        at = w["issued_on"]
        sheet = prices[w["reference_month"]]
        info = {p: pair(b, w["origin"], at, w["firmflow"][p]) for p, b in books.items()}
        months = [add_months(end, i) for i in range(-5, 1)]
        if sheet["public_by_day"] > at:
            raise ValueError("future input")
        cells = {}
        for k, c in w["cities"].items():
            old = "A" in c["flags"]
            bull = (
                k in PROVINCE
                and c["forecast_sign"]["J"] > 0
                and min(sheet["ticks"]["resale"][k][:2]) > 1000
            )
            signal = info[PROVINCE[k]] if k in PROVINCE else {"latest": False}
            ticks = []
            if bull and signal["latest"]:
                if any(m not in cal or str(cal[m][0]) > at for m in months):
                    raise ValueError("unavailable price quarter")
                ticks = [cal[m][1][k] for m in months]
            r = update(c, flags(old, bull, signal, ticks))
            if r["forecast_pct"]["A"] != c["forecast_pct"]["A"]:
                raise ValueError("changed LOADLEASE")
            cells[k] = r
        tape.append({**w, "cashshift": info, "cities": cells})
    return tape


def audit(seq, members, cal):
    rows = []
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            if not set(c["flags"]).intersection("CD"):
                continue
            p = PROVINCE[k]
            f = c["forecast_pct"]
            y = c["observed_pct"]
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            rows.append(
                {
                    "city": k,
                    "province": p,
                    "month": w["firmflow"][p]["month"],
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "flags": c["flags"],
                    "incremental": f["P"] != f["A"],
                    "net": -c["observed_sign"],
                    "adverse": adverse(ticks, 1),
                    "delta": abs(-f["J"] / 2 - y) - abs(f["J"] - y),
                }
            )
    variants = {a: [r for r in rows if a in r["flags"]] for a in "BCD"}
    variants["P-A"] = [r for r in rows if r["incremental"]]
    return {
        "ledger": rows,
        **{
            a: {
                **stress(v),
                "outside_hn": sum(r["net"] for r in v if r["province"] != "湖南"),
            }
            for a, v in variants.items()
        },
    }
