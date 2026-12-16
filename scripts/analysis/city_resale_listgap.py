"""Compare growth rates, never divide sales area by counts of listings."""

import csv
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from fractions import Fraction
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_listgap_source import COLUMNS
from .city_resale_monthly_source import CITIES
from .city_resale_stockflow import bounds, compatible

ARMS = "PHTMYVLF"


def load(raw, last_issue):
    reader = csv.DictReader(raw.decode().splitlines(), strict=True)
    if reader.fieldnames != COLUMNS:
        raise ValueError("unexpected listing columns")
    result = {}
    for r in reader:
        m = date.fromisoformat(r["month"] + "-01")
        k = r["city"]
        day = date.fromisoformat(r["public_by"])
        acquired = datetime.fromisoformat(r["acquired"])
        if (
            (m, k) in result
            or k not in CITIES
            or m.year != 2025
            or r["kind"] not in ("table", "text")
            or (r["kind"] == "table") != bool(r["area"])
            or day < add_months(m, 1)
            or acquired.utcoffset() != timedelta(hours=8)
            or acquired.date() < day
            or str(acquired.date()) <= last_issue
            or not all(
                re.fullmatch("AP[0-9]{18}", r[j]) for j in ("listing", "area_id")
            )
        ):
            raise ValueError("invalid month, source or available time")
        for key in ("units", "stock_yoy", "mom", "yoy", "area"):
            x = r[key]
            if key == "area" and r["kind"] == "text":
                continue
            if not re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?", x) or (
                bounds(x)[0] <= 0 if key in ("units", "area") else Fraction(x) < -100
            ):
                raise ValueError("invalid monthly value")
        result[m, k] = r
    if not result:
        raise ValueError("empty panel")
    return result


def gap(a, b):
    lo, hi = a
    left, right = b
    return int(lo > right) - int(hi < left)


def signal(r, prev):
    zero = (0, 0)
    mom, yoy, stock = [bounds(r[j]) for j in ("mom", "yoy", "stock_yoy")]
    x, y = gap(mom, zero), gap(yoy, zero)
    annual = gap(yoy, stock)
    sides = {"V": y, "L": -gap(stock, zero), "Y": annual, "F": x if x == y else 0}
    state = "missing"
    if prev:
        tables = prev["kind"] == r["kind"] == "table"
        if tables and not compatible(prev["area"], r["area"], r["mom"]):
            state = "area_conflict"
        else:
            a, b = bounds(prev["units"])
            c, d = bounds(r["units"])
            monthly = gap(mom, (100 * (c / b - 1), 100 * (d / a - 1)))
            primary = x if x == monthly == annual else 0
            sides.update(M=monthly, P=primary, H=primary, T=primary if tables else 0)
            state = "both_tables" if tables else "with_text"
    return sides, state


def decisions(rows, tape):
    out = []
    for t, issued, cells in tape:
        day = date.fromisoformat(t)
        month = add_months(day.replace(day=1), -2)
        for city, cell in cells.items():
            r = rows.get((month, city))
            if not r or r["public_by"] >= t:
                continue
            prev = rows.get((add_months(month, -1), city))
            if prev and prev["public_by"] >= t:
                prev = None
            sides, state = signal(r, prev)
            base = cell["joint"]
            moves = "".join(a for a in ARMS if sides.get(a, 0) * direction(base) < 0)
            by = max(r["public_by"], prev["public_by"] if prev else r["public_by"])
            delayed = "".join(
                a
                for a in moves
                if date.fromisoformat(by if a in "PHTM" else r["public_by"])
                + timedelta(days=7)
                < day
            )
            out.append(
                {
                    "origin": t,
                    "city": city,
                    "issued": issued,
                    "month": r["month"],
                    "state": state,
                    "base": base,
                    "sides": sides,
                    "moves": moves,
                    "delayed": delayed,
                }
            )
    return out


def evaluate(rows, arm, ts, n, base):
    cities = Counter()
    dates = Counter()
    loss = []
    delayed = 0
    for r in rows:
        if arm not in r["moves"]:
            continue
        x, y = r["base"], r["target"]
        z = x / 2 if arm == "H" else -x / 2
        if not direction(z):
            raise ValueError("changed coverage")
        gain = int(direction(z) == direction(y)) - int(direction(x) == direction(y))
        cities[r["city"]] += gain
        dates[r["origin"]] += gain
        loss.append(abs(z - y) - abs(x - y))
        if arm in r["delayed"]:
            delayed += gain
    net = dates.total()
    return {
        "moves": len(loss),
        "net": net,
        "hits": base["hits"] + net,
        "coverage": base["coverage"],
        "mae": base["mae"] + fsum(loss) / n,
        "city": dict(cities),
        "dates": dict(dates),
        "delayed_net": delayed,
        "drop_city": net - max([0, *cities.values()]),
        "drop_six": net
        - max([0, *(sum(dates[t] for t in ts[i : i + 6]) for i in range(len(ts) - 5))]),
    }


def compare(rows, ts, ref):
    pools = defaultdict(list)
    for r in rows:
        if "P" in r["sides"] and direction(r["base"]):
            pools[r["origin"], direction(r["base"])].append(r)
    random = fsum(
        sum("P" in r["moves"] for r in batch)
        * sum(-side * direction(r["target"]) for r in batch)
        / len(batch)
        for (_, side), batch in pools.items()
    )
    n, base = ref["n"], ref["scores"]["joint"]
    return {
        "n": n,
        "base": base,
        "paired": len(rows),
        "states": dict(Counter(r["state"] for r in rows)),
        "comparable": sum(map(len, pools.values())),
        "opposite": sum(
            direction(r["target"]) * direction(r["base"]) < 0
            for pool in pools.values()
            for r in pool
        ),
        "random_net": random,
        "arms": {a: evaluate(rows, a, ts, n, base) for a in ARMS},
    }


def passes(all_rows, recent):
    arms = all_rows["arms"]
    p = arms["P"]
    return (
        p["net"] > max(0, arms["F"]["net"], all_rows["random_net"])
        and min(p[k] for k in ("delayed_net", "drop_city", "drop_six")) > 0
        and p["mae"] <= min(all_rows["base"]["mae"], arms["H"]["mae"])
        and recent["arms"]["P"]["net"] >= 0
    )
