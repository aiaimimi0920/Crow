"""Convert dated notices into alternative office-day denominators, not signing records."""

import re
from calendar import monthrange
from datetime import date, timedelta
from fractions import Fraction
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_resale_bjratio import pack, trend
from .city_resale_tailturn import summarize


def adjustments(year, text):
    text = re.sub(r"\([^)]*\)", "", text)
    closed = set()
    work = set()
    for sentence in text.split("。"):
        if not sentence:
            continue
        dates = []
        for y, m, d in re.findall(
            r"(?:(\d{4})年)?(?:(\d{1,2})月)?(\d{1,2})日", sentence
        ):
            dates.append(date(int(y or year), int(m) if m else dates[-1].month, int(d)))
        if not dates:
            raise ValueError("unparsed notice")
        if "上班" in sentence:
            if any(d.weekday() < 5 for d in dates):
                raise ValueError("unexpected workday")
            work.update(dates)
        elif "放假" in sentence:
            if "至" in sentence:
                start, end = dates
                length = (end - start).days + 1
                n = re.search(r"共(\d+)天", sentence)
                if not 1 <= length <= 10 or (n and length != int(n[1])):
                    raise ValueError("invalid leave interval")
                closed.update(start + timedelta(days=i) for i in range(length))
            else:
                closed.update(dates)
        else:
            raise ValueError("unrecognized schedule")
    if closed & work:
        raise ValueError("conflicting calendar")
    return closed, work


def periods(t, notices):
    m = add_months(date.fromisoformat(t).replace(day=1), -1)
    if str(m.year) not in notices or notices[str(m.year)]["published"] >= t:
        raise ValueError("missing dated calendar")
    days = {m.replace(day=i) for i in range(1, monthrange(m.year, m.month)[1] + 1)}
    ordinary = {day for day in days if day.weekday() < 5}
    national = ordinary.copy()
    for key, source in notices.items():
        if key != "apec" and source["published"] < t:
            closed, extra = adjustments(int(key), source["calendar"])
            national.difference_update(closed)
            national.update(extra & days)
    local = national.copy()
    bj = notices["apec"]
    if bj["published"] < t:
        closed, extra = adjustments(2014, bj["calendar"])
        local.difference_update(closed)
        local.update(extra & days)
    return [
        [sum(d.day <= 15 for d in group), sum(d.day > 15 for d in group)]
        for group in (days, ordinary, national, local)
    ]


def consensus(votes):
    return votes[0] if len(set(votes)) == 1 else 0


def plan(snaps, notices):
    history = []
    result = {}
    for t, v in sorted(snaps.items()):
        if not v["full"]:
            continue
        days = periods(t, notices)
        e = v["early"]
        seq = [[Fraction(a * (n - e), b * e) for n in v["full"]] for a, b in days]
        if len(history) >= 3:
            center = [
                [median(x[i][j] for x in history) for j in (0, 1)] for i in range(4)
            ]
            votes = [
                consensus([trend(x, y), trend(x, [1, 1])])
                for x, y in zip(seq, center, strict=True)
            ]
            result[t] = {
                "explicit": v["explicit"],
                "days": days,
                "ratios": pack(seq),
                "center": pack(center),
                "signals": [consensus(votes), votes[2], votes[3], consensus(votes[:2])],
            }
        history.append(seq)
    return result


def stress(rows):
    # The affected origins are November and December 2014, each ±5 months.
    outside = [r for r in rows if not "2014-06" <= r["origin"][:7] <= "2015-05"]
    return {
        "outside": summarize(outside, "P"),
        "dated": summarize([r for r in rows if r["explicit"]], "P"),
    }
