"""Changes in regional year-to-date growth; no fabricated monthly flows."""

from collections import Counter
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_zonebuild import audit, extra, safe, update
from .city_resale_zoneflow import area
from .run_city_buyer_funds import latest


def compare(r, by_month, issued):
    if not r:
        return "unavailable", None
    if not r["investment"]:
        return "missing_current", None
    m = r["observation_month"]
    before = str(add_months(date.fromisoformat(m + "-01"), -1))[:7]
    if before[:4] != m[:4]:
        return "year_break", None
    old = by_month.get(before)
    if not old or old["public_by_day"] >= issued or not old["investment"]:
        return "missing_prior", None
    if old["investment"].keys() != r["investment"].keys():
        return "scope_break", None
    return "ok", old


def change(r, old, z):
    a, v = [r["sales"][z][j] - old["sales"][z][j] for j in (1, 3)]
    i = r["investment"][z][2] - old["investment"][z][2]
    return a, v, i, v - i


def vote(delta):
    a, v, i, q = delta
    side = safe(a, 1) if safe(v, 1) == safe(a, 1) else 0
    return {
        "P": side if side == safe(q, 2) else 0,
        "A": side,
        "B": side if side == safe(i, 1) else 0,
    }


def signals(r, old):
    keys = "ECWN" if "N" in r["sales"] else "ECW"
    local = {z: vote(change(r, old, z)) for z in keys}
    national = vote(change(r, old, "A"))["P"]
    return {
        z: {**local[z], "C": national, "D": local[keys[(i + 1) % len(keys)]]["P"]}
        for i, z in enumerate(keys)
    }


def replay(g, cal, lag, series):
    by_month = {r["observation_month"]: r for r in series}
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        r = latest(series, w["origin"], w["issued_on"]) if i >= 19 else None
        state, old = compare(r, by_month, w["issued_on"])
        votes = signals(r, old) if old else {}
        cells = {}
        for k, c in w["cities"].items():
            z = area(k, old["sales"]) if old else None
            cells[k] = update(c, [cal[m][1][k] for m in months], z, votes.get(z))
        info = {
            "report": r["observation_month"] if r else None,
            "prior": old["observation_month"] if old else None,
            "state": state,
            "votes": votes,
        }
        tape.append({**w, "plans": info, "cities": cells})
    return tape


def compare_sales(seq, keys):
    expected = Fraction(0)
    excluded: Counter[int] = Counter()
    tables: Counter[str] = Counter()
    for w in seq:
        cells = [w["cities"][k] for k in keys]
        for j in (-1, 1):
            gains = []
            count = 0
            for c in cells:
                if c["forecast_sign"]["J"] != j:
                    continue
                flags = c["flags"]
                if "P" in flags and "A" not in flags:
                    raise ValueError("outside sales pool")
                if "A" not in flags:
                    continue
                gain = -j * c["observed_sign"]
                gains.append(gain)
                if "P" in flags:
                    count += 1
                    for a in ("prior", "report"):
                        tables[w["plans"][a]] += gain
                else:
                    excluded[gain] += 1
            if gains:
                expected += Fraction(count * sum(gains), len(gains))
    return expected, excluded, tables


def details(seq, keys):
    z = audit(seq, keys)
    expected, excluded, tables = compare_sales(seq, keys)
    total = sum(z["by_report"].values())
    if sum(tables.values()) != 2 * total:
        raise ValueError("inconsistent table accounting")
    return {
        **z,
        "states": dict(Counter(w["plans"]["state"] for w in seq)),
        "within_sales": str(expected),
        "by_table": dict(tables),
        "excluded": {"saved": excluded[1], "harmed": excluded[-1], "flat": excluded[0]},
        "omit_one": total - max([0, *tables.values()]),
    }


def check(z, d):
    net = z["all"]["added"]["P"]["net"]
    return extra(z, d) and net > Fraction(d["within_sales"]) and d["omit_one"] > 0
