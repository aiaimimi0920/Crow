"""Balance-sheet conversion intervals. Quotients are proxies, not trading quotes."""

import re
from collections import Counter
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update

AMOUNT = re.compile(
    r"(本外币|人民币|外币)(?:各项)?(贷款|存款)余额(?:为)?"
    r"([0-9]+(?:\.[0-9]+)?)(万?亿美?元)"
)
RATE = re.compile(r"人民币汇率为1美元兑([0-9]+\.[0-9]+)元人民币")


def interval(text, unit):
    scale = 10000 if unit.startswith("万") else 1
    half = Fraction(scale, 2 * 10 ** len(text.partition(".")[2]))
    v = scale * Fraction(text)
    if v <= half:
        raise ValueError("nonpositive balance")
    return v - half, v + half


def difference(a, b):
    return a[0] - b[1], a[1] - b[0]


def ratio(book):
    gap = difference(book["本外币"], book["人民币"])
    lo, hi = book["外币"]
    if gap[0] <= 0:
        raise ValueError("nonpositive conversion")
    return gap[0] / hi, gap[1] / lo


def parse(text, m):
    accounts: dict[str, dict] = {"贷款": {}, "存款": {}}
    raw: dict[str, dict] = {"贷款": {}, "存款": {}}
    skipped = 0
    for hit in AMOUNT.finditer(text):
        currency, key, value, unit = hit.groups()
        if text[: hit.start()].endswith("对实体经济发放的"):
            if (currency, key, unit) != ("人民币", "贷款", "万亿元"):
                raise ValueError("unexpected narrower balance")
            skipped += 1
            continue
        allowed = ("亿美元", "万亿美元") if currency == "外币" else ("万亿元",)
        if currency in accounts[key] or unit not in allowed:
            raise ValueError("duplicate or misdenominated balance")
        accounts[key][currency] = interval(value, unit)
        raw[key][currency] = value + unit
    if skipped != int(m >= "2025-09") or any(len(x) != 3 for x in accounts.values()):
        raise ValueError("unmatched balance panel")
    a, b = map(ratio, accounts.values())
    fx = max(a[0], b[0]), min(a[1], b[1])
    if fx[0] > fx[1]:
        raise ValueError("disjoint implied conversions")
    rates = RATE.findall(text)
    if len(rates) != text.count("汇率") or len(rates) > 1:
        raise ValueError("ambiguous rate")
    if rates and not fx[0] <= Fraction(rates[0]) <= fx[1]:
        raise ValueError("reported rate outside implied range")
    gap = difference(accounts["贷款"]["外币"], accounts["存款"]["外币"])
    return {
        "balances": raw,
        "reported": rates[0] if rates else None,
        "fx": list(map(str, fx)),
        "gap": list(map(str, gap)),
    }


def move(now, old):
    lo, hi = difference(tuple(map(Fraction, now)), tuple(map(Fraction, old)))
    return int(lo > 0) - int(hi < 0)


def signal(book, at, t):
    m = max((k for k, r in book.items() if r["day"] < at), default=None)
    if m is None or m < add_months(t, -2):
        return {"skip": "stale"}
    dates = [add_months(m, j) for j in (0, -3, -6)]
    if any(d not in book or book[d]["day"] >= at for d in dates):
        return {"skip": "incomplete"}
    a, b, c = [book[d] for d in dates]
    return {
        "month": str(m)[:7],
        "day": a["day"],
        "currency": -move(a["fx"], b["fx"]),
        "previous": -move(b["fx"], c["fx"]),
        "balance": move(a["gap"], b["gap"]),
    }


def flags(j, tick, q):
    if not j or "skip" in q:
        return ""
    fx = q["currency"] == -j
    gap = q["balance"] == -j
    local = j * (tick - 1000) < 0
    p = fx and gap and local
    yes = p, fx and local, gap and local, fx and gap, p and q["previous"] == j
    return "".join(a for a, ok in zip("PABCD", yes, strict=True) if ok)


def replay(g, cal, lag, book):
    out = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        t = date.fromisoformat(w["origin"]).replace(day=1)
        q = signal(book, w["issued_on"], t) if i >= 19 else {"skip": "early"}
        cells = {}
        for k, c in w["cities"].items():
            j = c["forecast_sign"]["J"]
            tick = cal[m][1][k]
            cells[k] = {**update(c, flags(j, tick, q)), "tick": tick}
        out.append({**w, "cities": cells, "plans": q})
    return out


def audit(seq, members):
    seen = set()
    rows: dict[str, Counter] = {
        tag: Counter() for tag in ("local", "first", "up", "down")
    }
    per_month = {}
    months: Counter = Counter()
    for w in seq:
        q = w["plans"]
        if "skip" in q:
            months[q["skip"]] += 1
            continue
        a, b = q["currency"], q["balance"]
        if not a or not b:
            months["uncertain"] += 1
        elif a != b:
            months["disagree"] += 1
        else:
            months["up" if a > 0 else "down"] += 1
        count = 0
        for k in members:
            c = w["cities"][k]
            j = c["forecast_sign"]["J"]
            gain = -j * c["observed_sign"]
            if j * (c["tick"] - 1000) < 0:
                rows["local"].update(n=1, net=gain)
            if "P" not in c["flags"]:
                continue
            count += 1
            rows["up" if j < 0 else "down"].update(n=1, net=gain)
            if (k, q["month"]) not in seen:
                rows["first"].update(n=1, net=gain)
                seen.add((k, q["month"]))
        per_month[w["origin"]] = count
    return {**rows, "months": months, "per_month": per_month}
