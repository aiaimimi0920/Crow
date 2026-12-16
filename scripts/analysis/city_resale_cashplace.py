"""Same-date geographic controls for the locked Hubei experiment."""

from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_cashshift import weaker
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_provinceflow import PROVINCE
from .city_resale_provinceflow_source import link_date
from .city_resale_yearmean import update


def clocks(rows):
    loose, strict = {}, {}
    for r in rows:
        m = date.fromisoformat(r["observation_month"] + "-01")
        if m in loose:
            raise ValueError("duplicate report")
        loose[m] = r["published_at"][:10]
        strict[m] = max(loose[m], link_date(r["source_url"].split("/")[-2]))
    return {"published": loose, "strict": strict}


def eligible(clock, t, at):
    for lag in (1, 2):
        m = add_months(t, -lag)
        if m not in clock or clock[m] >= at:
            continue
        start = add_months(m, -16)
        if any(start < date(y, 1, 1) <= m for y in (2023, 2025, 2026)):
            return False
        return all(clock.get(add_months(m, -j), "9999-12-31") < at for j in range(17))
    return False


def choices(old, region, slow, alarms):
    ctrl = slow and region is None
    tests = (
        ctrl and "湖北" in alarms,
        False,
        ctrl and bool(alarms),
        ctrl and len(alarms) >= 2,
        ctrl,
    )
    return "".join(a for a, f in zip("PABCD", tests, strict=True) if old or f)


def price_window(cal, months, city):
    seen = [m in cal and city in cal[m][1] for m in months]
    if not seen[-1] or seen != sorted(seen):
        raise ValueError("gap in local price history")
    return all(seen)


def replay(seq, cal, prices, lag, clocks):
    tape = []
    for w in seq:
        end = history(cal, w, lag)[-1]
        at = w["issued_on"]
        t = date.fromisoformat(w["origin"]).replace(day=1)
        sheet = prices[w["reference_month"]]
        months = [add_months(end, j) for j in range(-5, 1)]
        if sheet["public_by_day"] > at or any(
            str(cal[m][0]) > at for m in months if m in cal
        ):
            raise ValueError("future price")
        alarms = [p for p, v in w["cashshift"].items() if v["both"]]
        cells = {}
        for k, c in w["cities"].items():
            region = PROVINCE.get(k)
            old = "A" in c["flags"]
            bull = (
                c["forecast_sign"]["J"] > 0
                and min(sheet["ticks"]["resale"][k][:2]) > 1000
            )
            ready = price_window(cal, months, k)
            slow = ready and bull and weaker([cal[m][1][k] for m in months])
            if (slow and region in alarms) != ("B" in c["flags"]):
                raise ValueError("unmatched own-province trigger")
            r = update(c, choices(old, region, slow, alarms))
            if r["forecast_pct"]["A"] != c["forecast_pct"]["A"]:
                raise ValueError("different LOADLEASE")
            r["hb_added"] = region == "湖北" and not old and "B" in c["flags"]
            r["price_ready"] = ready
            cells[k] = r
        tape.append(
            {
                **w,
                "alarms": alarms,
                "beijing_clock": {k: eligible(b, t, at) for k, b in clocks.items()},
                "cities": cells,
            }
        )
    return tape


def action(w, k, cal):
    c = w["cities"][k]
    t = date.fromisoformat(w["origin"]).replace(day=1)
    ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
    j = c["forecast_pct"]["J"]
    y = c["observed_pct"]
    return {
        "origin": w["origin"],
        "city": k,
        "province": PROVINCE.get(k, "对照"),
        "month": w["reference_month"],
        "issued": w["issued_on"],
        "net": -c["observed_sign"],
        "adverse": adverse(ticks, 1),
        "delta": abs(-j / 2 - y) - abs(j - y),
    }


def match(own, controls):
    if not own or not controls:
        return None
    return {
        "own": len(own),
        "other": len(controls),
        **{key: sum(r[key] for r in own) for key in ("net", "delta")},
        **{
            "expected_" + key: len(own) * mean(r[key] for r in controls)
            for key in ("net", "delta")
        },
    }


def audit(seq, keys, cal):
    on, off = [], []
    pairs = {}
    for w in seq:
        own = [action(w, k, cal) for k, c in w["cities"].items() if c["hb_added"]]
        ctrl = [
            action(w, k, cal)
            for k in keys
            if "D" in w["cities"][k]["flags"] and "A" not in w["cities"][k]["flags"]
        ]
        if "湖北" in w["alarms"]:
            on.extend(ctrl)
            entry = match(own, ctrl)
            if entry:
                pairs[w["origin"]] = entry
        else:
            off.extend(ctrl)
    return {
        "on": stress(on),
        "off": stress(off),
        "matched": pairs,
        "totals": {
            key: sum(r[key] for r in pairs.values())
            for key in (
                "own",
                "other",
                "net",
                "delta",
                "expected_net",
                "expected_delta",
            )
        },
    }
