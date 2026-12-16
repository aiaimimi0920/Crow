"""Trace apparently incompatible city index movements without imputing prices."""

from __future__ import annotations

from collections import Counter
from math import prod

from .city_newhome_dual_source import EN, NAMES, tick
from .city_resale_repair import KEYS, conflict
from .city_transfer_tables import EN_MONTHS, _market_cn, _parts, english
from .run_city_transfer_source import MONTHS, load


def intersect(a, b):
    def low(values):
        return prod(2 * v - 1 for v in values)

    def high(values):
        return prod(2 * v + 1 for v in values)

    return all(
        low(x) * 2000 ** len(y) <= high(y) * 2000 ** len(x) for x, y in ((a, b), (b, a))
    )


def extract(page, t, sizes):
    en = t in EN_MONTHS
    rows, width = (english(page, t, sizes=False), 4) if en else _market_cn(page, t)
    names = {**EN, **NAMES} if en else {k: k for k in KEYS}
    quotes = {}
    for row in rows:
        for i in (0, width):
            if i >= len(row) or row[i] not in names:
                continue
            k = names[row[i]]
            if k not in KEYS:
                continue
            if len(row) != 2 * width or k in quotes:
                raise ValueError("ambiguous resale quote")
            quotes[k] = [tick(row[i + 1]), tick(row[i + 2])]
            if t in ("2017-12", "2018-01", "2018-02"):
                if width != 4 or "2015年=100" not in page.text:
                    raise ValueError("changed base")
                quotes[k].append(tick(row[i + 3]))
    if quotes.keys() != KEYS:
        raise ValueError("incomplete city list")
    if sizes:
        seen = set()
        for body, stride in _parts(page, t):
            for row in body:
                if not row or row[0] not in names or names[row[0]] not in KEYS:
                    continue
                city = names[row[0]]
                if city in seen or len(row) != 1 + 3 * stride:
                    raise ValueError("ambiguous size row")
                seen.add(city)
                quotes[city].append([tick(v) for v in row[1::stride]])
        if seen != KEYS:
            raise ValueError("incomplete size comparison")
    return quotes


def read(index, files, books, months):
    needed = {MONTHS[MONTHS.index(t) - offset] for t in months for offset in (0, 1, 12)}
    data = {}
    evidence = {}
    for t in sorted(needed):
        main, other = (book[t] for book in books)
        sources = main["market_pages"]
        if (
            sources != other["market_pages"]
            or main["public_by_day"] != other["public_by_day"]
        ):
            raise ValueError("mismatched market versions")
        copies = []
        for h in sources:
            page = load(index.parent, files[h], h)
            if t in ("2016-01", "2021-01", "2026-01") and (
                "基期轮换" not in page.text
                or str(int(t[:4]) - 1) + "年作为新一轮" not in page.text
            ):
                raise ValueError("missing base note")
            copies.append(extract(page, t, t in months))
        if not copies or any(a != copies[0] for a in copies):
            raise ValueError("different source copies")
        data[t] = copies[0]
        for k, r in (main["ticks"] | other["ticks"]).items():
            if data[t][k][:2] != r[:2]:
                raise ValueError("source diverges from calendar")
        evidence[t] = {"pages": sources, "public_by_day": main["public_by_day"]}
    return data, evidence


def bridge(d, j, f, y, z):
    return {
        "jan_fixed": intersect([d[2], j[0]], [j[2]]),
        "feb_fixed": intersect([j[2], f[0]], [f[2]]),
        "both_fixed": intersect([d[2], j[0], f[0]], [f[2]]),
        "both_annual": intersect([d[1], j[0], f[0]], [f[1], y[0], z[0]]),
    }


def diagnose(data, flags):
    events = []
    for t, keys in sorted(flags.items()):
        i = MONTHS.index(t)
        for k in sorted(keys):
            a = data[t][k]
            b = data[MONTHS[i - 1]][k]
            c = data[MONTHS[i - 12]][k]
            if not conflict(a[0], b[1], a[1], c[0]):
                raise ValueError("unreproduced discrepancy")
            events.append(
                {
                    "month": t,
                    "city": k,
                    "mom": a[0],
                    "last_annual": b[1],
                    "annual": a[1],
                    "last_year_mom": c[0],
                    "bands": a[-1],
                    "within": min(a[-1]) <= a[0] <= max(a[-1]),
                }
            )
    checks = {
        k: bridge(
            *(
                data[t][k]
                for t in ("2017-12", "2018-01", "2018-02", "2017-01", "2017-02")
            )
        )
        for k in sorted(KEYS)
    }
    totals = Counter(r["month"][:4] for r in events)
    return {
        "events": events,
        "years": dict(totals),
        "outside": sum(not r["within"] for r in events),
        "bridge": checks,
        "incompatible": {
            name: [k for k, q in checks.items() if not q[name]]
            for name in next(iter(checks.values()))
        },
    }
