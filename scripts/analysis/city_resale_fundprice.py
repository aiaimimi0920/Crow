"""Condition Beijing funding signals on the price of mortgage credit at issue."""

from collections import Counter, defaultdict

from .city_resale_alarmcohort import distribution
from .city_resale_bankyear import outcomes
from .city_resale_bjfunding import CITY
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def read_rate(r, issued):
    if not r:
        return None
    if r["by"] >= issued:
        raise ValueError("unreleased rate")
    if not r["prior"]:
        return None
    if r["prior"]["by"] >= issued:
        raise ValueError("unreleased prior")
    return r["bp"] - r["prior"]["bp"]


def state(diff, h, grain):
    if diff is None:
        return "missing"
    if abs(diff) <= grain:
        return "unclear"
    return "confirm" if diff * h > 0 else "against"


def clock(g, ref):
    snapshots = {}
    for w, q in zip(g["windows"], ref["windows"], strict=True):
        if any(w[k] != q[k] for k in CLOCK):
            raise ValueError("rate clock mismatch")
        h, b = (q["vintage"][k] for k in ("H", "W"))
        if (h or {}).get("quarter") != (b or {}).get("quarter"):
            raise ValueError("rate source mismatch")
        snapshots[w["origin"]] = {
            "quarter": h["quarter"] if h else None,
            "housing": read_rate(h, w["issued_on"]),
            "spread": read_rate(b, w["issued_on"]),
        }
    return snapshots


def decision(old, h, r):
    a = old["actions"]
    speed = "P" in a
    rate = state(r["housing"], h, 1)
    spread = state(r["spread"], h, 2)
    if speed and "C" not in a:
        raise ValueError("missing registration")
    flags = ""
    if speed:
        if rate == "confirm":
            flags += "P"
        if rate in ("confirm", "unclear"):
            flags += "B"
        if spread == "confirm":
            flags += "C"
    if rate == "confirm":
        flags += "D"
    return {
        "actions": flags,
        "quarter": r["quarter"],
        "state": rate,
        "speed_match": speed,
    }


def replay(g, ref, quotes):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        r = ref["rows"].get(t, {}).get(CITY)
        rows = {}
        if r and "C" in r["actions"]:
            h = w["cities"][CITY]["forecast_sign"]["A"]
            rows[CITY] = decision(r, h, quotes[t])
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def matched(rows):
    buckets = defaultdict(list)
    for r in rows:
        if "D" in r["actions"]:
            buckets[r["quarter"], r["h"]].append(r)
    hist = Counter({0: 1})
    for group in buckets.values():
        n = sum("P" in r["actions"] for r in group)
        if not n:
            continue
        dest = Counter()
        for x, m in distribution([r["net"] for r in group], n).items():
            for y, v in hist.items():
                dest[x + y] += m * v
        hist = dest
    return {str(k): v for k, v in sorted(hist.items())}


def clean(t):
    return not ("2015-04" <= t[:7] <= "2016-02" or "2022-11" <= t[:7] <= "2023-09")


def breakdown(rows):
    first = {}
    for r in rows:
        first.setdefault((r["quarter"], r["h"]), r)
    return {
        "first": outcomes(list(first.values())),
        "early": outcomes([r for r in rows if r["origin"][:7] < "2019-10"]),
        "late": outcomes([r for r in rows if r["origin"][:7] >= "2019-10"]),
        "clean": outcomes([r for r in rows if clean(r["origin"])]),
    }


def diagnose(z):
    rows = z["audit"]["primary"]["ledger"]
    z["strata"] = matched(rows)
    z["credit"] = {
        tag: outcomes([r for r in rows if r["speed_match"] and r["state"] == tag])
        for tag in ("confirm", "against", "unclear", "missing")
    }
    z["periods"] = {
        a: breakdown([r for r in rows if a in r["actions"]]) for a in "PBCD"
    }
