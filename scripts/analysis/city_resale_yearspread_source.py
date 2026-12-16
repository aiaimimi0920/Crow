"""Verify the middle Y/Y column against both adjoining columns in early copies."""

import argparse
import csv
import re
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.city_reference import Tables

from . import city_resale_flatbase_source as fb
from .city_early_cross_source import manifest, metadata, tick
from .city_path_history import GB, SOURCES
from .run_city_regime import _verified

SOURCE = "docs/analysis/six-month/CITY_RESALE_YEARSPREAD_SOURCES_20261215.csv"
DIGEST = "3c8a2bdf8764050794b2a67d7acc99e19112bb282c2c7eb2d0cea04902b92dd9"


def annual(raw):
    rows = csv.reader(raw.decode().splitlines(), strict=True)
    if next(rows, None) != fb.HEADER:
        raise ValueError("unexpected Y/Y columns")
    results = {}
    for s, row in zip(manifest(), rows, strict=True):
        if row[:5] != metadata(s) or not all(
            re.fullmatch(r"[1-9][0-9]{2,3}", v) for v in row[5:]
        ):
            raise ValueError("wrong vintage or Y/Y units")
        results[date.fromisoformat(row[0] + "-01")] = (
            date.fromisoformat(row[1]),
            dict(zip(fb.CITIES, map(int, row[5:]), strict=True)),
        )
    return results


def middle(body, en, mm, fixed):
    found = {}
    for row in body:
        if len(row) != 8:
            raise ValueError("incomplete pair")
        for j in (0, 4):
            k = fb.NAMES.get(row[j]) if en else row[j]
            if k not in fb.CITIES:
                continue
            left, value, right = map(tick, row[j + 1 : j + 4])
            if k in found or (left, right) != (mm[k], fixed[k]):
                raise ValueError("unmatched Y/Y row")
            found[k] = value
    if set(found) != set(fb.CITIES):
        raise ValueError("missing Y/Y cities")
    return found


def parse(m, i, raw, mm, fixed):
    if m == "2011-08" and not i:
        raw = raw.replace(b"\xef\xbb\xbf<!-- /8962/", b"<!-- /8962/")
    html = raw.decode("gb18030" if SOURCES[m][i].split("/")[2] in GB else "utf-8-sig")
    if m == "2012-02" and i == 1:
        html = html[: html.rindex("</tr>") + 5] + "</table>"
    en = m in ("2011-11", "2012-01")
    heading = (
        ["Cities", "PriceIndicesofSecond-HandResidentialBuildings"]
        if en
        else ["城市", "二手住宅价格指数"]
    ) * 2
    labels = (["M/M", "Y/Y", "FixedBase"] if en else ["环比", "同比", "定基"]) * 2
    matches = []
    for part in re.findall(r"(?is)<table\b(?:(?!<table\b).)*?</table>", html):
        if ("Second-Hand" if en else heading[1]) not in part:
            continue
        page = Tables()
        page.feed(part)
        for _, rows in page.tables:
            if heading not in rows:
                continue
            h = rows.index(heading)
            if rows[h + 1] != labels:
                raise ValueError("wrong Y/Y header")
            body = rows[h + 2 :]
            matches.append(middle(body[1:-1] if en else body, en, mm, fixed))
    if not matches or any(v != matches[0] for v in matches):
        raise ValueError("missing or conflicting Y/Y")
    return matches[0]


def verify(folder):
    fixed = fb.rebuild(folder)
    if fixed != fb.CSV.read_bytes():
        raise ValueError("changed base")
    bases = fb.decode(fixed)
    yearly = annual(_verified(ROOT / SOURCE, DIGEST))
    mm = csv.DictReader(_verified(fb.ORIGINAL, fb.EARLY_SHA).decode().splitlines())
    count = 0
    for s, r in zip(manifest(), mm, strict=True):
        m = r["month"]
        anchor = {k: round(10 * v) for k, v in s["city_indices"].items()}
        anchor.update({k: int(r[k]) for k in fb.KEYS})
        for i, e in enumerate(s["evidence"]):
            raw = _verified(folder / f"{m}-{i + 1}.html", e["sha256"])
            if (
                parse(m, i, raw, anchor, bases[m][2])
                != yearly[date.fromisoformat(m + "-01")][1]
            ):
                raise ValueError("Y/Y changed")
            count += 1
    return count, len(yearly) * len(fb.CITIES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--copies", type=Path, required=True)
    print(
        verify(parser.parse_args().copies),
        sha256((ROOT / SOURCE).read_bytes()).hexdigest(),
    )
