"""Directional response to dated local housing eligibility and credit actions."""

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDXYQCLR"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def latest(events, at, *, kind=None, expanded=False, delay=0):
    eligible = []
    for r in events:
        if not (expanded or r["effective"]) or (kind and kind != r["kind"]):
            continue
        start = add_months(date.fromisoformat(r["ready"]), delay)
        if start < at <= add_months(start, 3):
            eligible.append((start, r))
    if not eligible:
        return None
    t = max(d for d, _ in eligible)
    current = [r for d, r in eligible if d == t]
    if len({r["sign"] for r in current}) > 1:
        return None
    return current[0]


def calls(events, at):
    return {
        "D": latest(events, at),
        "Y": latest(events, at, expanded=True),
        "Q": latest(events, at, kind="quota"),
        "C": latest(events, at, kind="credit"),
        "L": latest(events, at, delay=3),
    }


def apply(n, v, ticks, peer_twice):
    first, last = prod(ticks[:3]), prod(ticks[3:])
    speed = last - first
    s = direction(n)
    out = dict.fromkeys(ARMS, n)
    for a, r in v.items():
        if not r or s * r["sign"] >= 0:
            continue
        if a in "DY":
            out[a] = -n / 2
        if s * speed < 0:
            out[{"D": "B", "Y": "X"}.get(a, a)] = -n / 2
        if a == "D" and s * (2 * last - peer_twice) < 0:
            out["R"] = -n / 2
    return out


def replay(windows, clock, book, ids, train):
    own, peers, events = book
    rows = []
    for w in windows:
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        cells = {}
        market = None
        for k, c in w["cities"].items():
            v = calls(events.get(k, ()), date.fromisoformat(at))
            n = c["forecast_pct"]["N"]
            if any(v.values()):
                if market is None:
                    values = sorted(
                        prod(prices(peers, m, j, 3, at)) for j in peers[m]["ticks"]
                    )
                    if len(values) not in (16, 52):
                        raise ValueError("unexpected reference market")
                    i = len(values) // 2
                    market = values[i - 1] + values[i]
                p = apply(n, v, prices(own, m, k, 6, at), market)
            else:
                p = dict.fromkeys(ARMS, n)
            cells[k] = {**project(c, p), "event": v["D"], "news": v["Y"]}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = defaultdict(list)
    news = defaultdict(list)
    for w in rows:
        for k, c in w["cities"].items():
            if c.get("news"):
                news[c["news"]["id"]].append(c)
            r = c.get("event")
            if not r:
                continue
            events[r["id"]].append(c)
            by["ease" if r["sign"] > 0 else "tight"].append(c)
            if k != "北京":
                by["outside"].append(c)
            if not r["ready"].startswith("2023-09"):
                by["omit_cluster"].append(c)

    def first(batches, a):
        found = []
        for cs in batches.values():
            changed = [
                c for c in cs if c["forecast_sign"][a] != c["forecast_sign"]["N"]
            ]
            if changed:
                found.append(changed[0])
        return paired(found, a, "N")

    def summary(cs, arms):
        return {a: paired(cs, a, "N") for a in arms}

    return {
        "groups": {k: summary(cs, "BDR") for k, cs in by.items()},
        "strict": {k: summary(cs, "BDR") for k, cs in events.items()},
        "expanded": {k: summary(cs, "XY") for k, cs in news.items()},
        "first": {a: first(events if a in "BDR" else news, a) for a in "BDRXY"},
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for name in ("tight", "ease", "outside", "omit_cluster"):
        checks[name] = g["audit"]["groups"][name]["B"]["net"] > 0
    return {}
