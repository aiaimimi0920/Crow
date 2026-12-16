"""Audit short-window declines against separately published monthly totals."""

import csv
import re
from datetime import date, datetime, timedelta
from fractions import Fraction
from io import StringIO

from src.analysis.six_month.contracts import add_months

from .city_resale_askcredit import evaluate
from .city_resale_bjshift import adjustments

ARMS = "PSACW"


def register(raw, last_issue):
    rows = list(csv.DictReader(StringIO(raw.decode("utf8")), strict=True))
    seen = set()
    for r in rows:
        day = date.fromisoformat(r["published"])
        taken = datetime.fromisoformat(r["taken_at"])
        key = (r["city"], r["id"])
        if (
            key in seen
            or not all(key)
            or not r["anchor"].strip()
            or not re.fullmatch(r"[0-9a-f]{64}", r["sha256"])
            or not re.fullmatch(
                rf"https://www\.chinanews\.com\.cn/[a-z]+/{day:%Y/%m-%d}/[0-9]{{7,8}}\.shtml",
                r["url"],
            )
            or not r["url"].endswith("/" + r["id"] + ".shtml")
            or taken.utcoffset() != timedelta(hours=8)
            or taken.date() < day
            or taken.date().isoformat() <= last_issue
        ):
            raise ValueError("review source or acquisition clock")
        seen.add(key)
        if r["exclude"]:
            if any(r[k] for k in ("month", "metric", "units", "prior", "drop")):
                raise ValueError("excluded source with monthly data")
            continue
        month = date.fromisoformat(r["month"] + "-01")
        if (
            month >= day.replace(day=1)
            or r["metric"] not in {"成交", "签约", "网签"}
            or r["metric"] not in r["anchor"]
            or (r["prior"] and not r["drop"])
        ):
            raise ValueError("not a published whole month")
        for k in ("units", "prior"):
            if k == "prior" and not r[k]:
                continue
            if not re.fullmatch(r"[1-9][0-9]*", r[k]) or not re.search(
                rf"(?<![0-9]){r[k]}套", r["anchor"]
            ):
                raise ValueError("missing exact count")
            r[k] = int(r[k])
        if r["drop"] and (
            not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", r["drop"])
            or not 0 < Fraction(r["drop"]) < 100
            or not re.search(r"(下降|下跌)" + re.escape(r["drop"]) + "%", r["anchor"])
        ):
            raise ValueError("invalid printed percentage")
    if not rows:
        raise ValueError("empty source table")
    return rows


def half_step(text):
    return Fraction(1, 2 * 10 ** len(text.partition(".")[2]))


def agrees(current, prior, printed):
    change = Fraction(100 * (prior - current), prior)
    return change > 0 and abs(change - Fraction(printed)) < half_step(printed)


def confirm(rows, event, lag=0):
    day = date.fromisoformat(event["origin"])
    month = day.replace(day=1)
    now, before = [add_months(month, i).isoformat()[:7] for i in (-1, -2)]
    visible = [
        r
        for r in rows
        if not r["exclude"]
        and r["city"] == event["city"]
        and r["id"] not in event["ids"]
        and date.fromisoformat(r["published"]) + timedelta(days=lag) < day
    ]
    reports = [r for r in visible if r["month"] == now]
    counts = {r["units"] for r in reports}
    bases = {r["units"] for r in visible if r["month"] == before}
    bases.update(r["prior"] for r in reports if r["prior"])
    valid = []
    if len(bases) == 1:
        prior = next(iter(bases))
        valid = [
            r for r in reports if r["drop"] and agrees(r["units"], prior, r["drop"])
        ]
    actions = ""
    if len({r["units"] for r in valid}) == 1:
        actions = "A"
        if len(counts) == 1:
            actions += "C"
            paired = [r for r in valid if r["prior"]]
            if paired:
                actions += "S"
                if any(r["metric"] == "网签" for r in paired):
                    actions += "W"
    return {
        "month": now,
        "current": sorted(counts),
        "previous": sorted(bases),
        "reports": sorted(r["id"] for r in reports),
        "consistent": sorted(r["id"] for r in valid),
        "actions": actions,
    }


def compare(group, seq, rows):
    ledger = []
    for r in group["ledger"]:
        if "P" not in r["actions"]:
            continue
        event = {k: r[k] for k in ("origin", "city", "ids")}
        on_time, late = (confirm(rows, event, lag) for lag in (0, 7))
        ledger.append(
            {
                **event,
                **on_time,
                "actions": "P" + on_time["actions"],
                "delayed": "P" + late["actions"] if "P" in r["delayed"] else "",
                "quarters": r["quarters"],
                "base": r["base"],
                "y": r["y"],
            }
        )
    result = {"ledger": ledger}
    for tag, ts in (("all", seq), ("recent", seq[-70:])):
        prior = group[tag]
        ref = {"n": prior["n"], "scores": {"joint": prior["base"]}}
        subset = [r for r in ledger if r["origin"] in ts]
        # All variants retain credit exposure. The parent's own A skips quarter deletion.
        arms = {}
        for k in ARMS:
            selected = [
                {**r, "delayed": "P" if k in r["delayed"] else ""}
                for r in subset
                if k in r["actions"]
            ]
            arms[k] = evaluate(selected, "P", ts, ref)
        if arms["P"] != prior["arms"]["P"]:
            raise ValueError("changed ASKCREDIT replay")
        result[tag] = {"n": prior["n"], "base": prior["base"], "arms": arms}
    return result


def holiday(notice, news):
    if notice["published"] >= "2013-11-12":
        raise ValueError("calendar not available")
    closed, extra = adjustments(2013, notice["calendar"])
    days = []
    for month in (9, 10):
        dates = {date(2013, month, i) for i in range(1, 28)}
        days.append(
            len(({d for d in dates if d.weekday() < 5} - closed) | (extra & dates))
        )
    (row,) = [r for r in news if r["id"] == "5451179"]
    match = re.fullmatch(
        r"北京市二手住宅成交([0-9]+)套，较9月同期下降([0-9.]+)%", row["volume_anchor"]
    )
    if not match or row["published"] >= "2013-11-12":
        raise ValueError("unexpected holiday comparison")
    units, printed = int(match[1]), match[2]
    ratio = 100 - Fraction(printed)
    step = half_step(printed)
    lower = 100 * units // (ratio + step)
    upper = 100 * units // (ratio - step)
    candidates = [n for n in range(lower + 1, upper + 1) if agrees(units, n, printed)]
    return {
        "office_days": days,
        "implied_prior": candidates,
        "change_per_office_day_pct": [
            100 * (units * days[0] / (n * days[1]) - 1) for n in candidates
        ],
    }
