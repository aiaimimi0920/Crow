"""Compare the current resale index with 37 historical purchase-month proxies."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_modelclash import align

ARMS = "POYADFV"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-N",)


def votes(rows):
    """Latest first. Each published index is in tenths of 100."""
    if len(rows) != 60:
        raise ValueError("expected five complete years")
    annual = monthly = 1
    annual_base = monthly_base = 1
    direct = []
    chained = 0
    for i, ticks in enumerate(rows):
        monthly *= 2 * ticks[0] + 1
        monthly_base *= 2000
        if (i + 1) % 12 == 0:
            annual *= 2 * rows[i - 11][1] + 1
            annual_base *= 2000
            mixed, base = annual, annual_base
        elif i >= 24:
            mixed *= 2 * ticks[0] + 1
            base *= 2000
        if i >= 23:
            direct.append(mixed < base)
            chained += monthly < monthly_base
    return sum(direct), direct[0], chained


def decisions(total, short, chain, year):
    declining = year < 1000
    majority = total >= 19
    flags = (
        declining and majority,
        majority,
        declining,
        declining and total == 37,
        declining and short,
        declining and chain >= 19,
        declining and majority,
    )
    return "".join(a for a, v in zip(ARMS, flags, strict=True) if v)


def calendar(cal, w):
    m = date.fromisoformat(w["reference_month"] + "-01")
    first = add_months(m, -59)
    if first < min(cal):
        return []
    rows = [cal[add_months(m, -j)] for j in range(60)]
    if any(v["public_by_day"] > w["issued_on"] for v in rows):
        raise ValueError("unpublished history")
    return [v["ticks"] for v in rows]


def apply(c, flags):
    f = c["forecast_pct"]
    b = f["L"]
    p = {a: f[a] for a in "LBNJK"}
    for a in ARMS:
        p[a] = b if a not in flags else b / 2 if a == "V" else -b / 2
    return project(c, p)


def replay(rows, cal):
    result = []
    for w in rows:
        data = calendar(cal, w)
        cells = {}
        for k, c in w["cities"].items():
            item = None
            flags = ""
            if data and c["forecast_sign"]["L"] > 0:
                count, short, chain = votes([r[k] for r in data])
                year = data[0][k][1]
                flags = decisions(count, short, chain, year)
                item = {
                    "origin": w["origin"],
                    "city": k,
                    "count": count,
                    "year": year,
                    "short": short,
                    "chain": chain,
                    "flags": flags,
                    "baseline": c["forecast_pct"]["L"],
                    "truth": c["observed_sign"],
                    "pct": c["observed_pct"],
                }
            cells[k] = {**apply(c, flags), "record": item}
        result.append({**w, "cities": cells})
    return result


def subset(rows, index):
    result = []
    for w in rows:
        t = w["origin"]
        if t < min(index):
            cells = {
                k: {**apply(c, ""), "record": None} for k, c in w["cities"].items()
            }
        else:
            align(w, index[t])
            cells = {k: index[t]["cities"][k] for k in w["cities"]}
            if any(
                cells[k]["forecast_pct"][a] != c["forecast_pct"][a]
                for k, c in w["cities"].items()
                for a in "LBNJK"
            ):
                raise ValueError("unmatched calls")
        result.append({**w, "cities": cells})
    return result


def matched(tape):
    months = defaultdict(list)
    for r in tape:
        if r["year"] < 1000:
            months[r["origin"]].append(r)
    n = actions = contested = net = 0
    blind = Fraction()
    for records in months.values():
        active = [v for v in records if "P" in v["flags"]]
        n += len(records)
        actions += len(active)
        contested += 0 < len(active) < len(records)
        net -= sum(v["truth"] for v in active)
        blind -= Fraction(len(active), len(records)) * sum(v["truth"] for v in records)
    return {
        "eligible": n,
        "actions": actions,
        "contested_months": contested,
        "net": net,
        "blind": float(blind),
        "excess": float(net - blind),
    }
