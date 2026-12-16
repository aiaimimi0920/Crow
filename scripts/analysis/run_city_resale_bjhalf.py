"""Replay the two Beijing half-month speeds under the original issue clocks."""

import csv
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_bjhalf as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mtdguard-20261216-v1.json"
PARENT_SHA = "23608181f34d4ca519250c96d9f6af5153672dda0a7533f86d6cdfa5bcb2c2f9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BJHALF_PROTOCOL_20261216.md"
PROTOCOL_SHA = "7db00d69789d45ebd83cc8d2e28173e09707cb76c8d279d267c238f100ae690b"
TABLE = "docs/analysis/six-month/CITY_RESALE_BJHALF_SOURCES_20261216.csv"
TABLE_SHA = "341c682da2dbcae34c9304cd6a71d26bededc575e2985bdecd927f897a34d02b"
PRIOR = "city-resale-demandline-20261215-v1.json"


def articles(cache=None):
    raw = _verified(ROOT / TABLE, TABLE_SHA)
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    if len({r["url"] for r in rows}) != 41 or Counter(
        r["role"] for r in rows
    ) != Counter(half=33, full=5, partial=1, conflict=2):
        raise ValueError("unexpected articles")
    for r in rows:
        day = date.fromisoformat(r["published"])
        start = date.fromisoformat(r["month"] + "-01")
        next_month = add_months(start, 1)
        stamp = datetime.fromisoformat(r["verified_at"])
        n = r["units"] = int(r["units"])
        first = r["role"] == "half"
        match = re.fullmatch(
            r"https://www\.chinanews\.com\.cn/[a-z]+/"
            + day.strftime("%Y/%m-%d/")
            + r"(\d+\.shtml)",
            r["url"],
        )
        if (
            not match
            or not n > 0
            or not r["anchor"].endswith(str(n) + "套")
            or stamp.utcoffset() != timedelta(hours=8)
            or stamp > datetime.now(timezone.utc)
            or day > stamp.date()
            or not r["period"].startswith(str(start.month) + "月")
            or first != ("上半月" in r["period"])
            or not (
                start.replace(day=16) <= day < next_month
                if first
                else next_month <= day < next_month.replace(day=12)
            )
        ):
            raise ValueError("invalid publication or volume")
        if cache is not None:
            verify(cache, match[1], day, r)
    return rows


def verify(cache, name, day, r):
    from bs4 import BeautifulSoup

    path = (cache / name).resolve(strict=True)
    if path.parent != cache.resolve(strict=True):
        raise ValueError("unexpected article path")
    data = _verified(path, r["sha256"])
    encoding = "utf-8" if b"utf-8" in data[:500].lower() else "gb18030"
    soup = BeautifulSoup(data.decode(encoding, errors="replace"), "html.parser")
    (stamp,) = soup.select(".left_time,.left-time,.content_left_time")
    (body,) = soup.select(".left_zw")
    text = re.sub(r"\s+", "", body.get_text())
    offset = text.find(r["anchor"])
    if (
        not stamp.get_text(strip=True).startswith(day.strftime("%Y年%m月%d日"))
        or chr(65533) in text
        or "北京" not in text
        or offset < 0
        or r["period"] not in text[max(0, offset - 300) : offset]
    ):
        raise ValueError("article mismatch: " + name)


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, TABLE: TABLE_SHA})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    prior = read(doc, PRIOR)["initial"]["windows"]
    items = articles()
    stamp = max(r["verified_at"] for r in items)
    snapshots = {}
    for w, old in zip(panel["initial"]["windows"], prior, strict=True):
        t = w["origin"]
        r = model.snapshot(t, old, items)
        if r:
            snapshots[t] = r
    if len(snapshots) != 33:
        raise ValueError("lost a half-month report")
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= min(
            r["verified_at"][:10] for r in items
        ):
            raise ValueError("check real availability")
        tape = model.replay(g, snapshots)
        results[stage] = score(g, tape, cal)
    for stage, z in results.items():
        other = results["revision" if stage == "initial" else "initial"]
        previous = set()
        for i, w in enumerate(panel[stage]["windows"]):
            if stage == "initial" and not i:
                continue
            c = panel["revision" if stage == "initial" else "initial"]["windows"][
                i - int(stage == "initial")
            ]["cities"]["北京"]
            if c["forecast_sign"]["A"] == c["observed_sign"]:
                previous.add(w["origin"])
        q = z["half"] = model.breakdown(
            z["audit"]["primary"]["ledger"],
            other["audit"]["primary"]["ledger"],
            previous,
        )
        s = z["results"]["primary"]["all"]["scores"]
        z["checks"]["extra"] = all(
            s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
            for a in "BCD"
        ) and all(q["parts"][k]["P"]["net"] > 0 for k in ("early", "late", "dated"))
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bjhalf")
    out.update(
        snapshots=snapshots,
        post_hoc=True,
        independent_city_verified=False,
        bjhalf_available_at=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
