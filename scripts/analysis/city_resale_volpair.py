"""Seven distinct volume months behind two consecutive reversal alerts."""

import csv
import re
from collections import Counter
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_registered_volume import Record
from .city_resale_demandbridge import LOCAL
from .city_resale_flatfill import history
from .city_resale_loadwave import segments
from .city_resale_signedrelease import view
from .city_resale_yearmean import update
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_VOLPAIR_SOURCES_20261215.csv"
DIGEST = "706c32780b0b0891c413084bd0cd131ca8bdb626a86980a3f46bf3a4aacd5b1b"


def articles(cache=None):
    rows = list(
        csv.DictReader(
            _verified(ROOT / MANIFEST, DIGEST).decode().splitlines(), strict=True
        )
    )
    for r in rows:
        day = date.fromisoformat(r["published"])
        stamp = datetime.fromisoformat(r["retrieved"])
        match = re.fullmatch(
            r"https://www\.chinanews\.com\.cn/[a-z]+/"
            + day.strftime("%Y/%m-%d/")
            + r"(\d+\.shtml)",
            r["url"],
        )
        if (
            not match
            or stamp.utcoffset() != timedelta(hours=8)
            or stamp.date() < day
            or r["units"] + "套" not in r["anchor"]
        ):
            raise ValueError("invalid Beijing report")
        if cache is not None:
            from bs4 import BeautifulSoup

            raw = _verified(cache / match[1], r["sha256"])
            enc = "utf-8" if b"utf-8" in raw[:500].lower() else "gb18030"
            soup = BeautifulSoup(raw.decode(enc, errors="replace"), "html.parser")
            (body,) = soup.select(".left_zw")
            (clock,) = soup.select(".left-time,.content_left_time")
            page = re.sub(r"\s+", "", body.get_text())
            if (
                day.strftime("%Y年%m月%d日") not in clock.get_text()
                or "北京" not in page
                or r["anchor"] not in page
            ):
                raise ValueError("missing dated quotation")
    return rows


def inferred(n, change):
    # Admit a full last printed decimal either way, not just half a unit.
    r = 1000 + change
    return (n * 1000 + r) // (r + 1), n * 1000 // (r - 1)


def extend(data, rows, bounds=False):
    out = {m: list(v) for m, v in data.items()}
    for r in rows:
        m = date.fromisoformat(r["month"] + "-01")
        day = date.fromisoformat(r["published"])
        n = int(r["units"])
        direct = Record(m, add_months(m, 1) - timedelta(days=1), day, n)
        if direct not in out.setdefault(m, []):
            out[m].append(direct)
    if bounds:
        exact = set(out)
        for r in rows:
            m = date.fromisoformat(r["month"] + "-01")
            prev = add_months(m, -1)
            if r["change_per_mille"] == "-":
                continue
            if prev in exact:
                raise ValueError("review overlap of inferred and direct counts")
            for n in inferred(int(r["units"]), int(r["change_per_mille"])):
                out.setdefault(prev, []).append(
                    Record(
                        prev,
                        m - timedelta(days=1),
                        date.fromisoformat(r["published"]),
                        n,
                    )
                )
    return out


def signal(data, t):
    v = view(data, t, t, 1)
    if v["status"] != "ok":
        return None
    if v["published"] >= t:
        raise ValueError("late report")
    return {
        k: v[k] for k in ("period", "bounds", "published", "steady", "robust", "pairs")
    }


def scan(windows, cal, city, data):
    out = []
    expected = None
    for w in windows:
        t = w["origin"]
        day = date.fromisoformat(t)
        if day.day != 12 or (expected and day != expected):
            raise ValueError("unexpected cut or missing origin")
        expected = add_months(day.replace(day=1), 1).replace(day=12)
        ticks = []
        for j in range(-7, -1):
            m = add_months(day.replace(day=1), j)
            if m not in cal or city not in cal[m][1]:
                ticks.clear()
                continue
            if cal[m][0] >= day:
                raise ValueError("late price")
            ticks.append(cal[m][1][city])
        volume = signal(data, t)
        if volume and len(ticks) < 5:
            raise ValueError("missing prices")
        five = len(ticks) >= 5 and max(ticks[-5:]) < 1000
        s = bool(volume and volume["steady"] == 1)
        v = s and five
        prev = out[-1] if out else {}
        out.append(
            {
                "origin": t,
                "ticks": ticks,
                "volume": volume,
                "S": s,
                "V": v,
                "double": v and prev.get("V", False),
                "both": s and prev.get("S", False),
                "single": v and bool(prev.get("volume")) and not prev["V"],
                "six": len(ticks) == 6 and max(ticks) < 1000,
            }
        )
    return out


def losses(data, a, b):
    # Preserve the two original issue clocks. Removing an edition never grants
    # access to a later report, even when both refer to the same calendar month.
    t = date.fromisoformat(b["origin"])
    details = {}
    for j in range(-7, 0):
        m = add_months(t.replace(day=1), j)

        def survives(seq, month=m):
            reduced = {**data, month: seq}
            return all(
                (signal(reduced, r["origin"]) or {}).get("steady") == 1 for r in (a, b)
            )

        seq = data[m]
        cutoff = a["origin"] if j == -7 else b["origin"]
        details[str(m)[:7]] = {
            "month_lost": not survives([]),
            "records": [
                [str(r.public), r.units, not survives(seq[:i] + seq[i + 1 :])]
                for i, r in enumerate(seq)
                if not r.indexed and str(r.public) < cutoff
            ],
        }
    return details


def audit(rows, windows, data, city):
    counts: dict[str, Counter] = {
        k: Counter(n=0, up=0, net=0)
        for k in (
            "volume",
            "S",
            "V",
            "double",
            "single",
            "robust",
            "common",
            "current",
            "year_ago",
        )
    }
    ledger = []
    for i, (r, w) in enumerate(zip(rows, windows, strict=True)):
        if r["origin"] != w["origin"]:
            raise ValueError("misaligned outcome")
        y = w["cities"][city]["observed_sign"]
        tags = [k for k in ("volume", "S", "V", "double", "single") if r[k]]
        if r["double"]:
            a = rows[i - 1]
            if all(x["volume"]["robust"] == 1 for x in (a, r)):
                tags.append("robust")
            ledger.append({"origin": r["origin"], "y": y, "months": losses(data, a, r)})
        if i >= 13 and r["six"] and all(rows[i - j]["volume"] for j in (0, 1, 12, 13)):
            tags.append("common")
            if r["double"]:
                tags.append("current")
            if rows[i - 12]["both"]:
                tags.append("year_ago")
        for k in tags:
            counts[k].update(n=1, up=int(y > 0), net=y)
    return {"counts": counts, "ledger": ledger, "windows": rows}


def actions(rows, i, m):
    current = rows[i]
    flags = "A" if current["double"] else ""
    for r in reversed(rows[: i + 1]):
        if date.fromisoformat(r["origin"]).replace(day=1) < m:
            break
        for arm, key in zip("PBCD", ("double", "V", "both", "six"), strict=True):
            if r[key] and arm not in flags:
                flags += arm
    return flags


def replay(g, cal, lag, scans, marks):
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        cells = {}
        for k, c in w["cities"].items():
            flags = ""
            if k in LOCAL:
                j = i if k == "北京" else i - 19
                rows = scans[k]
                if j < 0 or rows[j]["origin"] != w["origin"]:
                    raise ValueError("different volume origin")
                if "V" in marks.pop((w["origin"], k), "") and not rows[j]["V"]:
                    raise ValueError("unreproduced direct alert")
                if c["forecast_sign"]["J"] < 0:
                    flags = actions(rows, j, m)
            cells[k] = update(c, flags)
        tape.append({**w, "cities": cells})
    if marks:
        raise ValueError("unused attribution")
    return tape


def pressure(tape):
    moves = [
        [w["origin"], k, c["observed_sign"]]
        for w in tape
        for k, c in w["cities"].items()
        if "P" in c["flags"]
    ]
    periods, index = segments(t for t, _, _ in moves)
    gains = [0] * len(periods)
    early = dict.fromkeys(LOCAL, 0)
    for t, k, y in moves:
        gains[index[t]] += y
        if t < "2026":
            early[k] += y
    return {
        "moves": moves,
        "early": early,
        "periods": periods,
        "gains": gains,
        "drop": sum(gains) - max([0, *gains]),
    }
