"""Use dated errors from the previous shadow ledger; never feed adjusted calls back."""

from collections import defaultdict
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_reboundpace import estimate

ARMS = "RMGLYT"


def shift(t, offset):
    return add_months(date.fromisoformat(t).replace(day=1), offset)


def bank(ledger, cal):
    result = defaultdict(list)
    for r in ledger:
        t = r["origin"]
        ready = max(str(cal[shift(t, i)][0]) for i in range(1, 7))
        x = r["values"]["joint"]
        for mode in (None, r["speed"]):
            result[direction(x), mode].append((ready, t, r["city"], r["target"] - x))
    return result


def revise(row, history, day):
    k, t = row["city"], row["origin"]
    x = row["values"]["joint"]
    side = direction(x)

    def lookup(n, mode):
        start = str(shift(t, -7 - n))[:7]
        end = str(shift(t, -8))[:7]
        refs = (r for r in history[side, mode] if start <= r[1][:7] <= end)
        obs = estimate(refs, k, day)
        return obs[0] if obs is not None else None

    d = {a: lookup(n, row["speed"]) for a, n in zip("RLY", (24, 12, 36), strict=True)}
    d["M"] = lookup(24, None)
    a, b = d["R"], d["M"]
    d["G"] = (
        min(a, b, key=abs) if a is not None and b is not None and a * b > 0 else None
    )
    d["T"] = row["delta"] if a is not None else None
    radius = abs(x) / 2
    values = {
        j: x + min(radius, max(-radius, v)) if v is not None else x
        for j, v in d.items()
    }
    if any(direction(v) != side for v in values.values()):
        raise ValueError("lost direction")
    y = row["target"]
    return {
        "origin": t,
        "city": k,
        "speed": row["speed"],
        "delta": d,
        "opposite": direction(y) * side < 0,
        "gain": {j: abs(y - x) - abs(y - v) for j, v in values.items()},
    }


def summarize(rows, n, base):
    z = {"n": n, "base": base}
    for a in ARMS:
        total = fsum(r["gain"][a] for r in rows)
        z[a] = {
            "supported": sum(r["delta"][a] is not None for r in rows),
            "gain": total / n,
            "mae": base - total / n if base is not None else None,
        }
    return z


def report(q, history, issued, origins, keys):
    rows = [revise(r, history, issued[r["origin"]]) for r in q["ledger"]]
    if len(origins) * len(keys) != q["all"]["n"]:
        raise ValueError("population drift")
    out = {"ledger": rows}
    for tag in ("all", "early", "shock", "late", "opposite", "recent"):
        ref = q[tag]

        def selected(r, tag=tag):
            t = r["origin"]
            return {
                "all": True,
                "early": t[:4] < "2020",
                "shock": "2020" <= t[:4] < "2022",
                "late": t[:4] >= "2022",
                "recent": t[:7] >= "2020-07",
                "opposite": r["opposite"],
            }[tag]

        out[tag] = summarize(
            [r for r in rows if selected(r)], ref["n"], ref["joint"]["mae"]
        )
    for tag, years in (("down", range(2022, 2026)), ("end", [2026])):
        months = {t for t in origins if int(t[:4]) in years}
        out[tag] = summarize(
            [r for r in rows if r["origin"] in months], len(months) * len(keys), None
        )
    cities = defaultdict(list)
    dates = defaultdict(list)
    for r in rows:
        cities[r["city"]].append(r["gain"]["R"])
        dates[r["origin"]].append(r["gain"]["R"])
    by_month = [fsum(dates[t]) for t in origins]
    total = fsum(by_month)
    out["drop_city"] = total - max(fsum(cities[k]) for k in keys)
    out["drop_year"] = total - max(
        fsum(by_month[i : i + 12]) for i in range(len(by_month) - 11)
    )
    return out


def passes(q):
    z = q["all"]
    return (
        z["R"]["gain"] > max(0, z["M"]["gain"], z["T"]["gain"])
        and min(q["drop_year"], q["drop_city"]) > 0
        and all(
            q[t]["R"]["gain"] >= 0
            for t in ("early", "shock", "down", "end", "opposite", "recent")
        )
    )
