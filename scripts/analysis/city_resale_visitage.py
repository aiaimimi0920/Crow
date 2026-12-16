"""One-use observation-month reconciliation and fixed-count timing comparisons."""

import csv
import re
from collections import Counter, defaultdict
from datetime import date
from itertools import pairwise
from math import comb

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_showing import agree, assign, records, verify
from .run_city_regime import _verified

SOURCE = "docs/analysis/six-month/CITY_RESALE_VISITAGE_SOURCES_20261215.csv"
DIGEST = "efe3abee191adb3638567fa2288074b8232d1bdd49aeba93d78e7823a804e9d4"
ACQUIRED = "2026-12-15T02:44:35.038254+08:00"
PAIRS = tuple(k + "-F" for k in "BOGADXYPZR") + (
    "B-J",
    "B-K",
    "B-N",
    "M-J",
    "T-K",
    "F-N",
    "B-O",
)


def sources(cache=None):
    new = list(
        csv.DictReader(
            _verified(ROOT / SOURCE, DIGEST).decode().splitlines(), strict=True
        )
    )
    if len(new) != 6 or len({r["id"] for r in new}) != 6:
        raise ValueError("different supplemental sample")
    for r in new:
        day = date.fromisoformat(r["published"])
        m = date.fromisoformat(r["month"] + "-01")
        if (
            r["city"] != "北京"
            or r["kind"] not in ("M", "D", "X")
            or r["side"] not in ("1", "-1")
            or not re.fullmatch("[0-9]{7,8}", r["id"])
            or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
            or not re.fullmatch(
                r"https://www[.]chinanews[.]com[.]cn/[a-z]+/"
                + day.strftime("%Y/%m-%d/")
                + r["id"]
                + r"[.]shtml",
                r["url"],
            )
            or not re.search("看房量|带看", r["quote"])
            or day < add_months(m, 1)
        ):
            raise ValueError("unmatched supplemental report")
        if cache is not None:
            verify(cache, r)
    return [r for r in records(cache) if r["kind"] == "M"], new


def first(rows, reports):
    out = {}
    seen = set()
    for (t, city), rs in sorted(assign(rows, reports).items()):
        fresh = [r for r in rs if (city, r["month"]) not in seen]
        if fresh:
            out[t, city] = fresh
            seen.update((city, r["month"]) for r in fresh)
    return out


def orders(rows, old, new):
    known = {(r["city"], r["month"]) for r in old}
    all_months = old + [r for r in new if r["kind"] == "M"]
    schedules = {
        "O": first(rows, old),
        "G": first(
            rows, [r for r in all_months if (r["city"], r["month"]) not in known]
        ),
        "B": first(rows, all_months),
        "D": first(rows, old + [r for r in new if r["kind"] != "X"]),
        "X": first(rows, old + new),
    }
    result = {}
    for t, city in set().union(*schedules.values()):
        m = str(add_months(date.fromisoformat(t), -1))[:7]
        result[t, city] = {
            a: [r for r in table.get((t, city), []) if r["month"] == m]
            for a, table in schedules.items()
        }
        result[t, city]["A"] = schedules["B"].get((t, city), [])
    following = dict(pairwise(w["origin"] for w in rows))
    for (t, k), group in list(result.items()):
        if group.get("B") and t in following:
            result.setdefault((following[t], k), {})["R"] = group["B"]
    return result


def predict(f, reports):
    p = {k: f[k] for k in "NJFK"}
    signals = {k: agree(reports.get(k, [])) for k in "BOGADXR"}
    b = signals["B"]
    signals.update(Y=-b, P=int(bool(b)), Z=-int(bool(b)), M=b, T=b)
    for arm, signal in signals.items():
        x = f[{"M": "J", "T": "K"}.get(arm, "F")]
        p[arm] = -x / 2 if signal * x < 0 else x
    return p, signals


def replay(rows, restored, calendar):
    seq, ledger = [], []
    for w, other in zip(rows, restored, strict=True):
        if any(
            w[a] != other[a]
            for a in ("origin", "issued_on", "reference_month", "target_month")
        ):
            raise ValueError("mismatched refilled issue")
        cells = {}
        for k, c in w["cities"].items():
            base = other["cities"][k]["forecast_pct"]
            f = c["forecast_pct"]
            if any(base[a] != f[a] for a in "KN"):
                raise ValueError("different controls")
            reports = calendar.get((w["origin"], k), {})
            if any(
                r["published"] >= w["issued_on"] for rs in reports.values() for r in rs
            ):
                raise ValueError("unpublished article")
            p, signals = predict({**f, "F": base["F"]}, reports)
            cells[k] = project(c, p)
            if any(reports.values()):
                ledger.append(
                    {
                        "origin": w["origin"],
                        "city": k,
                        "issued": w["issued_on"],
                        "ids": {
                            a: [r["id"] for r in rs] for a, rs in reports.items() if rs
                        },
                        "signals": signals,
                        "forecast": p,
                        "truth": c["observed_sign"],
                        "actual": c["observed_pct"],
                    }
                )
        seq.append({**w, "cities": cells})
    return seq, ledger


def timing(ledger):
    groups = defaultdict(list)
    for r in ledger:
        if r["signals"]["B"]:
            groups[r["city"]].append(r)
    out = {}
    for k, rs in groups.items():
        up = sum(r["signals"]["B"] > 0 for r in rs)
        # A flat forecast never changes, and flat truth cannot favor either side.
        eligible = [r for r in rs if r["forecast"]["F"] and r["truth"]]
        rise = sum(r["truth"] > 0 for r in eligible)
        fall = len(eligible) - rise
        neutral = len(rs) - len(eligible)
        hits = sum(r["forecast"]["F"] * r["truth"] > 0 for r in eligible)
        actual = sum(r["signals"]["B"] == r["truth"] for r in eligible) - hits
        histogram = Counter()
        for i in range(min(rise, up) + 1):
            for j in range(max(0, up - i - neutral), min(fall, up - i) + 1):
                ways = comb(rise, i) * comb(fall, j) * comb(neutral, up - i - j)
                histogram[i + fall - j - hits] += ways
        if histogram.total() != comb(len(rs), up):
            raise ValueError("incomplete timing distribution")
        out[k] = {
            "n": len(rs),
            "up": up,
            "net": actual,
            "totals": comb(len(rs), up),
            "at_least": sum(n for v, n in histogram.items() if v >= actual),
            "distribution": histogram,
        }
    return out
