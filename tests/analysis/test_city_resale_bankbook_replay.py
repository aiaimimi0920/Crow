"""A second spreadsheet reader plus exhaustive endpoint verification."""

import csv
import os
from datetime import date, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from io import BytesIO, StringIO
from itertools import product
from pathlib import Path
from urllib.parse import unquote

import pytest

from tests.analysis.test_city_resale_bankyear_replay import (
    FILES,
    assess,
    clocks,
    constant,
    verify_availability,
)
from tests.analysis.test_city_resale_bankyear_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankyear_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-bankbook-20261216-v1.json"
SHA = "681efcfd2f92129a9d5f081cf281f6d8595ca1b397b93ae0b461d404e1e0d458"
FACTS = "docs/analysis/six-month/CITY_RESALE_BANKBOOK_SOURCES_20261216.csv"
ZONE = timezone(timedelta(hours=8))


def facts(doc):
    data = (ROOT.parents[1] / FACTS).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][FACTS]
    return list(csv.DictReader(data.decode().splitlines()))


def read_book(data, k, m):
    import olefile
    import xlrd
    from openpyxl import load_workbook
    from pypdf import PdfReader

    def column(header):
        if k == "厦门":
            return header.index("本外币余额")
        if "月末余额" in header:
            return header.index("月末余额")
        return header.index(float(m.replace("-", ".")))

    if data.startswith(b"%PDF"):
        doc = PdfReader(BytesIO(data))
        text = doc.pages[0].extract_text()
        assert "本外币余额" in text
        entries = [
            r.strip().split()[:2]
            for r in text.splitlines()
            if len(r.split()) == 4 and ("贷款" in r or "存款" in r)
        ]
        days = [doc.metadata.creation_date, doc.metadata.modification_date]
    elif data.startswith(b"PK"):
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
        assert k == "北京" and "本外币" in wb.sheetnames[0]
        rows = list(wb.worksheets[0].values)
        col = column(rows[2])
        entries = [(r[0], r[col]) for r in rows[3:] if r[0]]
        days = [wb.properties.created, wb.properties.modified]
        wb.close()
    else:
        wb = xlrd.open_workbook(file_contents=data, on_demand=True, logfile=StringIO())
        if k == "北京":
            sh = wb.sheet_by_name("存贷款--本外币表")
        else:
            (sh,) = [
                s
                for s in wb.sheets()
                if s.nrows > 2 and "本外币余额" in s.row_values(2)
            ]
        col = column(sh.row_values(2))
        entries = [
            (sh.cell_value(i, 0), sh.cell_value(i, col)) for i in range(3, sh.nrows)
        ]
        wb.release_resources()
        with olefile.OleFileIO(BytesIO(data)) as book:
            props = book.getproperties("\x05SummaryInformation", convert_time=True)
            days = [props.get(i) for i in [12, 13]]
    written = max(
        (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(ZONE).date()
        for d in days
        if d
    )

    def take(name):
        x = next(v for label, v in entries if name in "".join(str(label).split()))
        return int((Decimal(str(x)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    return [
        take(k) for k in ["各项存款", "各项贷款", "住户存款", "住户贷款", "中长期贷款"]
    ], str(written)


@pytest.mark.skipif(
    not all(os.getenv(k) for k in ("CROW_BANK_BJ", "CROW_BANK_XM", "CROW_BANK_WH"))
    or not (ROOT / LAST).exists(),
    reason="requires original releases",
)
def test_combined_currency_workbooks():
    doc = load(LAST, SHA)
    reported = {(r["city"], r["month"]): r for r in facts(doc)}
    assert len(reported) == 272
    for k, name in FILES.items():
        for r in load(name, doc["inputs"][name])["sources"]:
            m = r["observation_month"]
            if k == "武汉":
                folder = Path(os.environ["CROW_BANK_WH"])
                f = folder / (
                    m[:4]
                    + "年1-"
                    + str(int(m[-2:]))
                    + "月"
                    + Path(r["image_url"]).suffix
                )
                assert sha256(f.read_bytes()).hexdigest() == r["image_sha256"]
                assert (
                    sha256(
                        (
                            folder / sha256(r["source_url"].encode()).hexdigest()
                        ).read_bytes()
                    ).hexdigest()
                    == r["snapshot_sha256"]
                )
                continue
            row = reported.pop((k, m))
            url = r["attachment_url"]
            if k == "厦门":
                f = Path(os.environ["CROW_BANK_XM"]) / (
                    "xm-" + sha256(url.encode()).hexdigest()
                )
            else:
                f = Path(os.environ["CROW_BANK_BJ"]) / unquote(
                    url.split("/beijing/")[-1]
                ).replace("/", "-")
            raw = f.read_bytes()
            assert sha256(raw).hexdigest() == r["attachment_sha256"] == row["sha256"]
            nums, saved = read_book(raw, k, m)
            assert saved == row["file_day"] and nums == [
                int(row[key])
                for key in (
                    "deposits",
                    "loans",
                    "home_deposits",
                    "home_loans",
                    "home_long",
                )
            ], (k, m, nums, saved)
    assert not reported


def books(doc, mode):
    prior = clocks(doc)
    out = {"武汉": {}} if mode == "total" else {}
    if mode == "total":
        for r in load(FILES["武汉"], doc["inputs"][FILES["武汉"]])["sources"]:
            if "deposit_hundredths_yi" in r:
                j = ix(r["observation_month"])
                out["武汉"][j] = (*prior["武汉"][j], r["deposit_hundredths_yi"])
    for r in facts(doc):
        k, m = r["city"], r["month"]
        day = max(date.fromisoformat(r["file_day"]), prior[k][ix(m)][0])
        assert str(day) == r["public_by"]
        loan = int(
            r[{"total": "loans", "household": "home_loans", "long": "home_long"}[mode]]
        )
        dep = int(r["deposits" if mode == "total" else "home_deposits"])
        out.setdefault(k, {})[ix(m)] = (day, loan, m, dep)
    return out


@lru_cache(None)
def votes(nums):
    scores = [[], [], [], []]
    for eps in product((-1, 1), repeat=6):
        a, b, c, x, y, z = [2 * n + e for n, e in zip(nums, eps, strict=True)]
        r, s, t = Fraction(a, x), Fraction(b, y), Fraction(c, z)
        for group, v in zip(
            scores, (r / s - s / t, r - s, a * c - b * b, x * z - y * y), strict=True
        ):
            group.append(v)
    return [constant(v) for v in scores]


def rebuild(g, dates, prices, banks, delay):
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        m = max(q for q, d in dates.items() if d <= w["issued_on"])
        for k, series in banks.items():
            if k not in w["cities"]:
                continue
            f = w["cities"][k]["forecast_pct"]["A"]
            if f * (prices[m][k] - 1000) <= 0:
                continue
            h = 1 if f > 0 else -1
            r = assess(
                k, {j: v[:3] for j, v in series.items()}, w["issued_on"], delay, h
            )
            r["actions"] = ""
            if r.get("annual", {}).get("state") == "ready":
                ds = [series[ix(r["month"]) - i][3] for i in (0, 12, 24)]
                v = votes(tuple(r["annual"]["values"] + ds))
                a, b, c, _ = [x * h < 0 for x in v]
                arms = "".join(
                    k
                    for k, ok in zip("PBCD", [a, c, a and c, a and b], strict=True)
                    if ok
                )
                r.update(actions=arms, deposits=ds, ratio_votes=v)
            moves.setdefault(t, {})[k] = r
    return moves


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_annual_ratio_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for mode, report in {
            "total": z,
            "late": z["delayed"],
            **z["alternatives"],
        }.items():
            late = mode == "late"
            moves = rebuild(
                g,
                dates,
                prices,
                books(doc, "total" if late else mode),
                7 if late else 0,
            )
            assert moves == report["rows"]
            verify_stats(report, g, labels, moves)
            verify_availability(report, g, labels, moves)
            if report is z:
                verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
