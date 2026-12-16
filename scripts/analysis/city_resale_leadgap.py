"""Check for a new-home lead already visible before the resale revision."""

import json
from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band, extra_checks, releases
from .city_reversal_metrics import paired
from .run_city_regime import _verified

__all__ = ("ARMS", "PAIRS", "audit", "calendars", "extra_checks", "replay")
ARMS = "NBDACRLF"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
FILES = (
    "city-newhome-dual-source-20261213-v1.json",
    "city-newhome-reference-20261214-v1.json",
)


def calendars(doc, books):
    out = []
    for f, cal in zip(FILES, books, strict=True):
        records = json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))["sources"]
        other = {}
        for r in records:
            m = date.fromisoformat(r["observation_month"] + "-01")
            if (
                m in other
                or m not in cal
                or r["ticks"].keys() != cal[m]["ticks"].keys()
                or any(r[k] != cal[m][k] for k in ("public_by_day", "market_pages"))
            ):
                raise ValueError("unmatched new-home panel")
            other[m] = r
        if other.keys() != cal.keys():
            raise ValueError("incomplete new-home series")
        out.append((cal, other))
    return out


def lead(new, resale, s):
    weak = prod(2 * v - s for v in new)
    strong = prod(2 * v + s for v in resale)
    absolute = s * (weak - 2000**3) > 0
    relative = s * (weak - strong) > 0
    a, b = prod(new), prod(resale)
    nominal = s * (a - 10**9) > 0 and s * (a - b) > 0
    return absolute, relative, nominal


def signals(books, old, now, k, s):
    def quarter(info):
        t = date.fromisoformat(info["reference_month"] + "-01")
        return [prices(cal, t, k, 3, info["issued_on"]) for cal in books]

    resale, new = quarter(old)
    a, r, plain = lead(new, resale, s)
    latest, supply = quarter(now)
    return {
        "D": False,
        "B": a and r,
        "C": a,
        "R": r,
        "A": plain,
        "L": all(lead(supply, latest, s)[:2]),
        "F": all(lead(resale, new, s)[:2]),
    }


def replay(windows, clock, book, ids, train):
    data, books = book
    old = {w["origin"]: w for w in data[1]["initial"]}
    rows = []
    for w, info in releases(windows, clock, (data, books[0]), ids):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            flags = None
            if k in info:
                s, prior, _ = info[k]
                flags = signals(books, old[t], clock[t], k, s)
                p.update({a: n if yes else prior for a, yes in flags.items()})
            cells[k] = {**project(c, p), "flags": flags}
        rows.append({"origin": t, "cities": cells})
    return rows


def selection(groups):
    expected = Fraction()
    observed = 0
    mixed = 0
    for cs in groups.values():
        keep = [c for c in cs if c["flags"]["B"]]
        mixed += int(0 < len(keep) < len(cs))
        expected += Fraction(len(keep) * paired(cs, "N", "D")["net"], len(cs))
        observed += paired(keep, "N", "D")["net"]
    return {"expected": float(expected), "actual": observed, "mixed": mixed}


def audit(rows):
    by = defaultdict(list)
    batches = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            flags = c.get("flags")
            if not flags:
                continue
            side = c["forecast_sign"]["N"]
            batches[t, side].append(c)
            group = band(c)
            tag = str(int(flags["C"])) + str(int(flags["R"]))
            for name in ("all", tag, tag + "_" + str(side), group, group + "_" + tag):
                by[name].append(c)
            events.append([t, k, side, group, "".join(a for a in ARMS[2:] if flags[a])])
    return {
        "events": events,
        "selection": selection(batches),
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }
