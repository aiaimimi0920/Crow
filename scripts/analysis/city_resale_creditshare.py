"""Use separately published household and all-loan growth rates on each issue clock."""

import csv
from datetime import date
from decimal import Decimal
from fractions import Fraction
from math import prod

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_provinceflow import PROVINCE
from .city_resale_provinceflow_source import link_date
from .city_reversal_metrics import paired
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_CREDITSHARE_SOURCES_20261215.csv"
DIGEST = "7ffc0fc941a4313faa2930fe75cbec0c030dc1dea1dece953fe99bdabcad9ac5"
ARMS = "PTCLQHID"
PAIRS = tuple(a + "-B" for a in ARMS) + (
    "P-N",
    "P-K",
    "P-J",
    "P-C",
    "P-L",
    "P-Q",
    "P-T",
)
REGION = {**PROVINCE, "北京": "北京"}
CUTS = (date(2023, 1, 1), date(2025, 1, 1))


def read():
    records = csv.DictReader(
        _verified(ROOT / MANIFEST, DIGEST).decode().splitlines(), strict=True
    )
    book = {}
    for r in records:
        m = date.fromisoformat(r["month"] + "-01")
        if (
            m in book
            or r["published"] != max(r["listed"], r["dated"])
            or r["strict"] != max(r["published"], link_date(r["url"].split("/")[-2]))
        ):
            raise ValueError("invalid publication")
        if not r["month"] < r["published"][:7] or r["strict"] >= r["taken"][:10]:
            raise ValueError("wrong clock")
        if (r["status"] == "ok") != bool(r["household"] and r["total"]):
            raise ValueError("wrong pair status")
        book[m] = r
    if len(book) != 135:
        raise ValueError("incomplete reports")
    return book


def band(rate):
    x = Decimal(rate)
    half = Fraction(1, 2 * 10 ** (-x.as_tuple().exponent))
    return Fraction(x) - half, Fraction(x) + half


def growth(now, old):
    return (
        Fraction(2 * now - 1, 2 * old + 1) - 1,
        Fraction(2 * now + 1, 2 * old - 1) - 1,
    )


def vote(h, a):
    return int(h[0] > max(a[1], 0)) - int(h[1] < a[0])


def signal(book, origin, at, clock):
    narrative = clock != "available"
    t = date.fromisoformat(origin).replace(day=1)
    m = next(
        (
            k
            for k in (add_months(t, -1), add_months(t, -2))
            if k in book and book[k][clock] < at
        ),
        None,
    )
    if m is None:
        return {"state": "stale"}
    info = {"month": str(m)[:7]}
    count = 2 if narrative else 14
    start = add_months(m, 1 - count)
    if any(
        start < cut <= m for cut in (CUTS + (date(2026, 1, 1),) if narrative else CUTS)
    ):
        return {**info, "state": "break"}
    rows = [book.get(add_months(m, -i)) for i in range(count)]
    if any(not r or r[clock] >= at or r["status"] != "ok" for r in rows):
        return {**info, "state": "gap"}
    if not narrative and len({r["scope"] for r in rows}) != 1:
        return {**info, "state": "currency"}

    def bounds(i, key):
        return (
            band(rows[i][key]) if narrative else growth(rows[i][key], rows[i + 12][key])
        )

    now, old = [vote(bounds(i, "household"), bounds(i, "total")) for i in (0, 1)]
    return {
        **info,
        "state": "ok",
        "now": now,
        "old": old,
        "joint": now if now == old else 0,
        "last_day": max(r[clock] for r in rows),
    }


def annual(ticks):
    if len(ticks) != 12:
        raise ValueError("expected one year")
    return int(prod(2 * v - 1 for v in ticks) > 2000**12) - int(
        prod(2 * v + 1 for v in ticks) < 2000**12
    )


def decide(b, info, guard, price):
    ok = info["state"] == "ok"
    local = ok and b * price < 0
    main = local and info["joint"] == price
    flags = {
        "P": main,
        "T": guard["state"] == "ok" and b * price < 0 and guard["joint"] == price,
        "C": ok and b * info["joint"] < 0,
        "L": local,
        "Q": local and info["now"] == price,
        "I": main and b < 0,
        "D": main and b > 0,
    }
    p = {a: -b / 2 if on else b for a, on in flags.items()}
    p["H"] = b / 2 if main else b
    return p


def replay(rows, cal, events, bj, banks):
    events = {(e["origin"], e["city"]): e for e in events}
    seq, tape = [], []
    for w in rows:
        t, at = w["origin"], w["issued_on"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        reports = {p: signal(bank, t, at, "available") for p, bank in banks.items()}
        reports["北京"] = signal(bj, t, at, "published")
        strict = signal(bj, t, at, "strict")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            e = events.pop((t, k), None)
            if e and (e["issued"] != at or e["j"] != f["J"]):
                raise ValueError("different baseline")
            b = e["forecast"]["B"] if e else f["J"]
            p = dict.fromkeys(ARMS, b)
            if k in REGION:
                info = reports[REGION[k]]
                guard = strict if k == "北京" else info
                price = None
                if info["state"] == "ok" or guard["state"] == "ok":
                    price = annual(prices(cal, m, k, 12, at))
                    p = decide(b, info, guard, price)
                tape.append(
                    {
                        "origin": t,
                        "issued": at,
                        "city": k,
                        "b": b,
                        "price": price,
                        "report": info,
                        "strict": guard,
                        "truth": c["observed_sign"],
                        "changed": "".join(a for a in ARMS if p[a] != b),
                    }
                )
            cells[k] = project(c, {**p, "B": b, **{a: f[a] for a in "NJK"}})
        seq.append({**w, "cities": cells})
    if events:
        raise ValueError("unused baseline")
    return seq, tape


def regions(seq):
    return {
        r: {
            a: paired(
                [c for w in seq for k, c in w["cities"].items() if REGION.get(k) == r],
                a,
                "B",
            )
            for a in ("PT" if r == "北京" else "P")
        }
        for r in sorted(set(REGION.values()))
    }
