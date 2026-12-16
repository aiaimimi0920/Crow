"""Half-year lag in provincial credit versus a matched city-only comparison."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_provinceflow import CITIES, PROVINCE, trend
from .city_reversal_metrics import paired

ARMS = "PALCQDXH"
PAIRS = tuple(a + "-B" for a in ARMS) + (
    "P-N",
    "P-J",
    "P-K",
    "P-L",
    "P-C",
    "P-Q",
    "P-A",
)


def slowing(now, old):
    if len(old) != 3 or len(now) != 3:
        raise ValueError("expected two quarters")
    weak = [x + 1 < y for x, y in zip(now, old, strict=True)]
    return (
        weak[-1]
        and sum(weak) >= 2
        and prod(2 * x + 1 for x in now) < prod(2 * x - 1 for x in old)
    )


def compare(book, info, issued):
    if info["state"] != "ok":
        return None
    m = date.fromisoformat(info["month"] + "-01")
    series = [trend(book, add_months(m, -i), issued) for i in (0, 3, 6)]
    if series[0]["joint"] != info["joint"] or series[0]["last_day"] != info["last_day"]:
        raise ValueError("different common signal")
    if any(r["state"] != "ok" for r in series):
        return None
    return [r["joint"] < 0 for r in series]


def decide(b, credit, cool):
    current, quarter, half = credit
    main = half and cool
    flags = {
        "P": main,
        "A": half,
        "L": cool,
        "C": current and cool,
        "Q": quarter and cool,
        "D": main and current,
        "X": main and not current,
    }
    result = {a: -b / 2 if flag else b for a, flag in flags.items()}
    result["H"] = b / 2 if main else b
    return result


def replay(rows, cal, banks, calendar):
    seq, tape = [], []
    for w, day in zip(rows, calendar, strict=True):
        t, at = w["origin"], w["issued_on"]
        if (t, at) != (day["origin"], day["issued"]):
            raise ValueError("wrong issue")
        reports = day["reports"]
        credit = {p: compare(banks[p], v, at) for p, v in reports.items()}
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            b = c["forecast_pct"]["B"]
            calls = dict.fromkeys(ARMS, b)
            prov = PROVINCE.get(k)
            if b > 0 and prov and credit[prov] is not None:
                now = prices(cal, m, k, 3, at)
                old = prices(cal, add_months(m, -12), k, 3, at)
                cool = slowing(now, old)
                calls = decide(b, credit[prov], cool)
                tape.append(
                    {
                        "city": k,
                        "origin": t,
                        "month": reports[prov]["month"],
                        "credit": credit[prov],
                        "cool": cool,
                        "now": now,
                        "old": old,
                        "truth": c["observed_sign"],
                        "b": b,
                    }
                )
            cells[k] = project(
                c, {**calls, **{a: c["forecast_pct"][a] for a in "BNKJ"}}
            )
        seq.append({**w, "cities": cells})
    return seq, tape


def timing(tape):
    """Conditional expectation under uniform placement of cooling report months."""
    months = defaultdict(list)
    for e in tape:
        if e["cool"]:
            months[(PROVINCE[e["city"]], e["month"])].append(e)
    groups = defaultdict(list)
    for (prov, month), batch in months.items():
        selected = {r["credit"][2] for r in batch}
        if len(selected) != 1:
            raise ValueError("inconsistent vote on a reused report")
        # Count a Dec/Jan reuse once, in the first eligible issue year.
        year = min(r["origin"] for r in batch)[:4]
        groups[(prov, year)].append((selected.pop(), -sum(r["truth"] for r in batch)))
    expected = Fraction(0)
    actual = n = mixed = 0
    for batch in groups.values():
        count = sum(x for x, _ in batch)
        n += count
        mixed += int(0 < count < len(batch))
        actual += sum(y for x, y in batch if x)
        expected += Fraction(count * sum(y for _, y in batch), len(batch))
    return {
        "reports": len(months),
        "selected": n,
        "mixed": mixed,
        "actual": actual,
        "expected": float(expected),
        "excess": float(actual - expected),
    }


def audit(seq, tape):
    result = {}
    for prov, group in CITIES.items():
        entries = [e for e in tape if e["city"] in group]
        pool = [c for w in seq for k, c in w["cities"].items() if k in group]
        result[prov] = {
            **paired(pool, "P", "B"),
            "timing": timing(entries),
            "eligible": len(entries),
            "missed": sum(e["truth"] < 0 for e in entries),
        }
    return result
