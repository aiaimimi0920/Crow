"""Test whether visible annual leadership survives three base months rolling off."""

from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_dualleader import replay as previous

ARMS = "PARLQCVHX"
PAIRS = tuple(a + "-B" for a in ARMS) + (
    "P-N",
    "P-J",
    "P-K",
    "P-A",
    "P-R",
    "P-L",
    "P-Q",
    "P-V",
)


def bounds(year, ticks, half, chain):
    if len(ticks) != 12:
        raise ValueError("expected twelve months")

    def end(s):
        if chain:
            return Fraction(prod(2 * x + s for x in ticks[3:]), 2000**9)
        return Fraction((2 * year + s) * 2000**2, prod(2 * x - s for x in ticks[:3]))

    return end(-half), end(half)


def edge(x):
    (a, b), (c, d) = x
    return (a, b, a - d, b - c)


def leads(table, k):
    y, _, d, _ = table[k]
    local = y > 1 and d > 0
    return local, local and all(
        y > v[1] or d > v[3] for name, v in table.items() if name != k
    )


def projection(pair, m, at):
    if add_months(m, -11) < min(pair[0]):
        return None
    tables = [{} for _ in range(3)]
    for k in pair[0][m]["ticks"]:
        raw = [(cal[m]["ticks"][k][1], prices(cal, m, k, 12, at)) for cal in pair]
        for target, (half, chain) in zip(
            tables, [(1, False), (1, True), (0, False)], strict=True
        ):
            target[k] = edge([bounds(year, ticks, half, chain) for year, ticks in raw])
    return tables


def retained(tables, k):
    if tables is None:
        return ""
    strict, chain, nominal = tables
    local, p = leads(strict, k)
    q = leads(chain, k)[1]
    v = leads(nominal, k)[1]
    return "".join(
        a
        for a, on in zip("PLQCVX", (p, local, q, p and q, v, not p), strict=True)
        if on
    )


def replay(rows, pair, series, base, prior):
    seq, log = previous(rows, series, base)
    if log != prior:
        raise ValueError("different leader ledger")
    out = []
    tape = []
    for w in seq:
        m = date.fromisoformat(w["reference_month"] + "-01")
        active = any(
            c["forecast_pct"]["A"] != c["forecast_pct"]["B"]
            for c in w["cities"].values()
        )
        tables = projection(pair, m, w["issued_on"]) if active else None
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            b = f["B"]
            p = dict.fromkeys(ARMS, b)
            p.update(A=f["A"], R=f["P"])
            if f["A"] != b:
                flags = retained(tables, k)
                p.update(dict.fromkeys(flags, -b / 2))
                if "P" in flags:
                    p["H"] = b / 2
                tape.append(
                    {
                        "city": k,
                        "origin": w["origin"],
                        "truth": c["observed_sign"],
                        "flags": flags,
                        "full": tables is not None,
                        "persistent": f["P"] != b,
                    }
                )
            cells[k] = project(c, {**p, **{a: f[a] for a in "BNJK"}})
        out.append({**w, "cities": cells})
    return out, tape
