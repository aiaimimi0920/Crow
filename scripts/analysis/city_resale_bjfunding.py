"""Beijing mortgage releases on two public clocks, with no fabricated missing months."""

import re
from collections import Counter
from datetime import date, datetime, timedelta
from math import comb

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

CITY = "北京"


def prepare(items):
    events = []
    months = set()
    for key, r in items.items():
        day = date.fromisoformat(r["published"])
        stamp = datetime.fromisoformat(r["retrieved"])
        if (
            not re.fullmatch(r"[0-9]{7,8}", key)
            or not re.fullmatch(
                r"https://www\.chinanews\.com\.cn/[a-z]+/"
                + day.strftime("%Y/%m-%d/")
                + key
                + r"\.shtml",
                r["url"],
            )
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
            or stamp.utcoffset() != timedelta(hours=8)
            or stamp.date() < day
        ):
            raise ValueError("invalid source or timestamp")
        speed = None
        month = None
        value = None
        if "speed" in r:
            speed, marker = r["speed"]
            if type(speed) is not int or speed not in (-1, 0, 1) or not marker:
                raise ValueError("invalid speed")
        if "volume" in r:
            period, n, kind, marker = r["volume"]
            month = date.fromisoformat(period + "-01")
            if (
                month in months
                or month > day
                or type(n) is not int
                or not n
                or n <= -100
                or kind not in ("home", "general")
                or not marker
            ):
                raise ValueError("invalid monthly report")
            months.add(month)
            value = (1 if n > 0 else -1, kind)
        if value is None and speed is None:
            raise ValueError("empty report")
        events.append((day, key, speed, month, value))
    return sorted(events)


def evidence(events, t, start, end, delay):
    days = set()
    changes = set()
    ids = []
    volume = home = 0
    source = None
    state = "absent"
    for day, key, h, month, value in events:
        available = day + timedelta(days=delay)
        if start <= available < end and h is not None:
            changes.add(h)
            days.add(day)
            ids.append(key)
        if month == add_months(t, -1):
            if day < t:
                state = "early"
            elif available >= end:
                state = "late"
            else:
                state = "used"
                source = key
                volume, kind = value
                home = volume if kind == "home" else 0
    return {
        "reports": ids,
        "days": len(days),
        "conflict": len(changes) > 1,
        "speed": next(iter(changes)) if len(changes) == 1 else 0,
        "volume": volume,
        "home": home,
        "source": source,
        "status": state,
    }


def calls(info, t, last, mode):
    s = info["speed"]
    if mode == "two" and info["days"] < 2:
        s = 0
    if mode == "turn" and (not last or last[1] * s >= 0 or add_months(last[0], 6) < t):
        s = 0
    v = info["volume"]
    return {"P": s, "B": info["home"], "C": s if s == v else 0, "D": v}


def replay(g, cal, stage, events, mode):
    tape = []
    audit = {}
    last = None
    start = date.min
    for w in g["windows"]:
        history(cal, w, 2 if stage == "initial" else 1)
        t = date.fromisoformat(w["origin"]).replace(day=1)
        end = date.fromisoformat(w["issued_on"])
        info = evidence(events, t, start, end, 7 if mode == "delay" else 0)
        votes = calls(info, t, last, mode)
        if info["speed"]:
            last = t, info["speed"]
        start = end
        rows = {}
        if info["reports"] or info["status"] != "absent":
            audit[w["origin"]] = {**info, "votes": votes}
            h = w["cities"][CITY]["forecast_sign"]["A"]
            if h and any(votes.values()):
                rows[CITY] = {
                    "actions": "".join(a for a, v in votes.items() if h * v < 0),
                    "votes": votes,
                }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, audit


def allocation(seq):
    # Distribution of exact direction hits for a fixed number of upward calls.
    counts = Counter(y for h, y in seq)
    n = sum(h == 1 for h, y in seq)
    hits = sum(h == y for h, y in seq)
    ways = Counter()
    for i in range(min(n, counts[1]) + 1):
        for j in range(min(n - i, counts[-1]) + 1):
            k = n - i - j
            if k <= counts[0]:
                ways[i + counts[-1] - j] += (
                    comb(counts[1], i) * comb(counts[-1], j) * comb(counts[0], k)
                )
    return {
        "n": len(seq),
        "up": n,
        "hits": hits,
        "always_up": counts[1],
        "always_down": counts[-1],
        "at_least": sum(m for h, m in ways.items() if h >= hits),
        "total": comb(len(seq), n),
    }


def diagnose(z, info):
    z["evidence"] = info
    rows = z["audit"]["primary"]["ledger"]
    z["allocation"] = {}
    for a in "PBCD":
        used = [r for r in rows if r["votes"][a]]
        q = z["allocation"][a] = allocation(
            [(r["votes"][a], r["current"]) for r in used]
        )
        q["baseline"] = sum(r["h"] == r["current"] for r in used)
        if q["hits"] - q["baseline"] != z["audit"]["primary"][a]["net"]:
            raise ValueError("unmatched directional score")
    z["conflicts"] = [t for t, r in info.items() if r["conflict"]]
    z["opposed"] = [t for t, r in info.items() if r["volume"] * r["speed"] < 0]
