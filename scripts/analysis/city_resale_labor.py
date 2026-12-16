"""Do relative labour-market pressures identify local rebounds in a falling market?"""

import csv
import re
from collections import Counter
from datetime import date, datetime, timedelta
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_labor_source import FIELDS, PERIODS, URL
from .city_resale_bullmix import dedup
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthbase import score
from .city_resale_synthfold import amount, passes
from .city_resale_synthgap import outside
from .city_resale_synthrate import capped
from .city_resale_turnfern import settle
from .city_resale_whmix import month


def load(raw):
    reader = csv.DictReader(raw.decode("utf8").splitlines(), strict=True)
    rows = list(reader)
    if reader.fieldnames != list(FIELDS) or [r["period"] for r in rows] != PERIODS:
        raise ValueError("unexpected survey calendar")
    book = {}
    for r in rows:
        key = r["period"]
        day = date.fromisoformat(r["published"])
        stamp = date.fromisoformat(r["stamped"])
        taken = datetime.fromisoformat(r["retrieved"])
        ref = URL.fullmatch(r["url"])
        if (
            not ref
            or ref[1] != stamp.strftime("%Y%m")
            or ref[2] != stamp.strftime("%Y%m%d")
            or month(str(day), -1) != key
            or taken.utcoffset() != timedelta(hours=8)
            or taken.date() < max(day, stamp)
            or None in r
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
            or any(not re.fullmatch("[0-9]{1,2}", r[a]) for a in "NLHM")
        ):
            raise ValueError("invalid survey record")
        book[key] = {
            "published": str(day),
            "archive": str(max(day, stamp)),
            "retrieval": str(taken.date()),
            "large": int(r["L"]) - int(r["N"]),
            "migrant": int(r["M"]) - int(r["H"]),
        }
    return book


def signal(book, t, issued, clock):
    key = next(
        (m for i in (-1, -2) if (m := month(t, i)) in book and book[m][clock] < issued),
        None,
    )
    if not key:
        return None
    prev = month(key + "-01", -12)
    if prev not in book or book[prev][clock] >= issued:
        return None
    now, old = book[key], book[prev]
    large, migrant = (now[a] - old[a] for a in ("large", "migrant"))
    return {
        "period": key,
        "prior": prev,
        "available": max(now[clock], old[clock]),
        "large": large,
        "migrant": migrant,
        "actions": ("P" if max(large, migrant) < 0 else "")
        + "B"
        + ("C" if large < 0 else "")
        + ("D" if migrant < 0 else ""),
    }


def local(ticks):
    return ticks[-1] > 1000 and prod(ticks[-3:]) > prod(ticks[:3])


def plan(tape, stage, book, clock, cal, caps):
    times = {}
    rows = []
    for t, issued, cells in tape:
        info = signal(book, t, issued, clock)
        if info is None:
            continue
        times[t] = info
        ref = month(t, -2 if stage == "initial" else -1)
        prices = [
            cal[add_months(date.fromisoformat(ref + "-01"), j)] for j in range(-5, 1)
        ]
        if any(str(d) > issued for d, _ in prices) or len(cells) != 68:
            raise ValueError("unavailable local prices")
        for k, v in sorted(cells.items()):
            ticks = [x[k] for _, x in prices]
            cap = caps[t, k]
            if cap >= 0 or not local(ticks):
                continue
            rows.append(
                {
                    "origin": t,
                    "city": k,
                    "stage": stage,
                    "issued": issued,
                    "month": ref,
                    "ticks": ticks,
                    "R": v["R"],
                    "cap": cap,
                    "h": -1,
                    "actions": info["actions"],
                    "value": amount(v["R"], cap),
                }
            )
    return times, rows


def timing(times, rows):
    gains = Counter(dict.fromkeys(times, 0))
    for r in rows:
        gains[r["origin"]] += r["net"]
    years = Counter(t[:4] for t in times)
    result = {"months": dict(gains), "oracle": sum(max(0, v) for v in gains.values())}
    for a in "PBCD":
        active = {t for t, v in times.items() if a in v["actions"]}
        counts = Counter(t[:4] for t in active)
        result[a] = {
            "selected": len(active),
            "used": len({r["origin"] for r in rows if a in r["actions"]}),
            "net": sum(gains[t] for t in active),
            "expectation": fsum(
                v * counts[t[:4]] / years[t[:4]] for t, v in gains.items()
            ),
        }
    return result


def assess(tape, rows, times, prior):
    q = {"ledger": rows, "timing": timing(times, rows)}
    for tag, valid in (
        ("all", lambda r: True),
        ("recent", lambda r: r["origin"] >= tape[-70][0]),
        ("late", lambda r: r["origin"] >= tape[-52][0]),
        ("other", lambda r: r["city"] != "北京"),
        ("outside", lambda r: outside(r["origin"])),
    ):
        part = [r for r in rows if valid(r)]
        z = q[tag] = score(part, prior[tag], tape[-5][0])
        z["scores"]["fold"] = prior[tag]["scores"]["fold"]
        z["shrink"] = {
            a: z["scores"]["cap"]["mae"]
            + fsum(r["half"] for r in part if a in r["actions"]) / z["n"]
            for a in "PBCD"
        }
    return q


def qualify(q):
    v = q["timing"]["P"]
    if not passes(q) or v["net"] <= v["expectation"]:
        return False
    for tag in ("all", "recent"):
        scores = q[tag]["scores"]
        p = scores["P"]
        if p["mae"] > q[tag]["shrink"]["P"] or any(
            p["hits"] <= scores[a]["hits"]
            or p["mae"] > scores[a]["mae"]
            or p["coverage"] < scores[a]["coverage"]
            for a in "BC"
        ):
            return False
    return True


def replay(panel, old, cal, prior, book, span, mirror):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        caps = capped(tape, g["groups"], span[s], mirror[s])
        if any(signal(book, t, d, "retrieval") for t, d, _ in tape):
            raise ValueError("review survey retrieval")
        z = out[s] = {"checks": {"independent": False}}
        for clock in ("archive", "published"):
            times, rows = plan(tape, s, book, clock, cal, caps)
            targets = labels(g["windows"], cal)
            settle(rows, targets, cal)
            for r in rows:
                y = r["y"] = targets[r["origin"], r["city"]][0]
                loss = abs(y - r["cap"])
                r.update(
                    delta=abs(r["value"] - y) - loss, half=abs(-r["value"] - y) - loss
                )
            p = z[clock] = {"timeline": times}
            for a in GROUPS:
                part = [r for r in rows if r["city"] in g["groups"][a]]
                p[a] = assess(tape, part, times, prior[s][a])
    for clock in ("archive", "published"):
        for a in GROUPS:
            pair = dedup([r for z in out.values() for r in z[clock][a]["ledger"]], "P")
            for z in out.values():
                q = z[clock][a]
                q["paired"] = pair
                if clock == "archive":
                    z["checks"][a] = qualify(q)
    return out
