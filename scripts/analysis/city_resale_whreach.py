"""Local growth in smaller homes: conditional feasibility vs observed district averages."""

from datetime import date, timedelta
from decimal import Decimal
from itertools import product

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_landentry import GROUPS, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_whmix import audit
from .city_resale_whmix_source import bounds


def units(row):
    return sum(v[0] for v in row["values"].values())


def reconstruction(r, q):
    n = units(q)
    ranges = [
        range((lo * n + 19999) // 20000, hi * n // 20000 + 1)
        for lo, hi in bounds(r["shares"])
    ]
    small = [a + b for a, b, c, d in product(*ranges) if a + b + c + d == n]
    area = Decimal(r["sales"]["area_10k_m2"])
    step = Decimal(1).scaleb(area.as_tuple().exponent)
    aligned = 2 * abs(q["total"] - area * 1000000) <= step * 1000000
    pre = "预签约" in r["scope"]
    return {
        "n": n,
        "solutions": len(small),
        "area": aligned,
        "pre": pre,
        "range": [min(small), max(small)] if small and aligned and not pre else None,
    }


def reconcile(info, wh, district, cut):
    m = date.fromisoformat(info["month"] + "-01")
    months = (add_months(m, -1), m)
    if any(district[i]["by"] >= cut or district[i]["state"] != "ok" for i in months):
        return {"available": False}
    a, b = [reconstruction(wh[str(i)[:7]], district[i]) for i in months]
    up = None
    if a["range"] and b["range"]:
        up = b["range"][0] > a["range"][1]
    return {
        "available": True,
        "before": a,
        "after": b,
        "increased": up,
        "small_mix": info["shares"] == "++--",
        "higher_total": b["n"] > a["n"],
    }


def shift(n, a, m, b):
    # Both areas have a half-unit reporting interval, in the same units.
    if min(n, m) <= 0:
        return 0
    diff = 2 * (b * n - a * m)
    return int(diff > n + m) - int(diff < -n - m)


def district_change(a, b):
    small, large = 0, 0
    for k, (n, x) in a["values"].items():
        m, y = b["values"][k]
        if m * a["days"] > n * b["days"]:
            s = shift(n, x, m, y)
            small += s < 0
            large += s > 0
    size = len(a["values"])
    n, m = units(a), units(b)
    up = m * a["days"] > n * b["days"]
    city = shift(n, a["total"], m, b["total"])
    growing = sum(
        b["values"][k][0] * a["days"] > v[0] * b["days"] for k, v in a["values"].items()
    )
    flags = "".join(
        k
        for k, v in zip(
            "PBCD",
            (2 * small > size, city < 0, 2 * large > size, 2 * growing > size),
            strict=True,
        )
        if up and v
    )
    return {
        "districts": size,
        "up": up,
        "city": city,
        "growing": growing,
        "small": small,
        "large": large,
        "flags": flags,
    }


def first(book, t, cut, seen):
    m = max((k for k, v in book.items() if k < t and v["by"] < cut), default=None)
    if not m or m < add_months(t, -2):
        return {"source": "late"}
    tag = str(m)[:7]
    a, b = book.get(add_months(m, -1)), book[m]
    if (
        not a
        or a["by"] >= cut
        or a["state"] != "ok"
        or b["state"] != "ok"
        or a["scope"] != b["scope"]
    ):
        return {"source": "excluded", "month": tag}
    if m in seen:
        return {"source": "repeat", "month": tag}
    seen.add(m)
    return {"source": "used", "month": tag, **district_change(a, b)}


def decisions(tape, books, wh, prev, delay):
    states, moves = {}, {}
    seen = {k: set() for k in books}
    for t, issued, cells in tape:
        cut = date.fromisoformat(issued) - timedelta(days=delay)
        m = date.fromisoformat(t).replace(day=1)
        states[t] = {}
        for k, book in books.items():
            r = states[t][k] = first(book, m, cut, seen[k])
            old = prev[t][k]
            if (
                old["source"] == "used"
                and r["source"] == "used"
                and r["month"] == old["month"]
            ):
                r["shares"] = old["shares"]
            if k == "武汉" and old["source"] == "used":
                r["reconciliation"] = reconcile(old, wh, book, cut)
            if r["source"] == "used" and direction(cells[k]["R"]) == -1:
                if direction(-cells[k]["R"] / 2) != 1:
                    raise ValueError("lost coverage")
                moves.setdefault(t, {})[k] = {
                    "actions": r["flags"],
                    "month": r["month"],
                }
    return states, moves


def replay(g, stage, cal, old, parent, wh, books):
    tape = calls(g, old, stage, cal)
    targets = labels(g["windows"], cal)
    result = {"checks": {"independent": False}}
    for delay in ("0", "7"):
        original = parent[delay]
        states, moves = decisions(tape, books, wh, original["states"], int(delay))
        rows = ledger(tape, moves, targets)
        out = result[delay] = {"states": states, "groups": {}}
        for k in GROUPS:
            seq = tape if k == "primary" else tape[19:]
            study = audit(seq, g["groups"][k], targets, rows, original["groups"][k])
            del study["consistent"]
            out["groups"][k] = study
    for k in GROUPS:
        main = result["0"]["groups"][k]
        p = main["audit"]["P"]
        good = (
            min(
                p["adverse"],
                p["drop_year"],
                p["spaced"],
                main["excluding"]["P"]["net"],
                result["7"]["groups"][k]["audit"]["P"]["net"],
            )
            > 0
        )
        for tag in ("all", "recent"):
            s = main[tag]["scores"]
            for a in "JR":
                good &= (
                    s["P"]["hits"] > s[a]["hits"]
                    and s["P"]["mae"] <= s[a]["mae"]
                    and s["P"]["coverage"] >= s[a]["coverage"]
                )
        result["checks"][k] = good
    return result
