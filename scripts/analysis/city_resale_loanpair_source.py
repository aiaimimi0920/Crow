"""Reconcile municipal RMB maturity splits against the original provincial copies."""

import argparse
import csv
import io
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_cashgeo import load
from .city_resale_cashgeo_source import article, columns, tidy
from .city_resale_provinceflow_source import ZONE, link_date, scaled, spreadsheet_day
from .city_xiamen_credit_source import extract
from .run_city_regime import _verified
from .run_city_xiamen_credit import LOCAL, LOCAL_SHA

OUTPUT = "docs/analysis/six-month/CITY_RESALE_LOANPAIR_SOURCES_20261216.csv"
TOWNS = {"石家庄": ("shijiazhuang", "131438", 14), "厦门": ("xiamen", "127690", 8)}
VALUES = ("household", "short", "long", "consumer", "business")
FIELDS = (
    "area",
    "month",
    "page",
    "listed",
    "dated",
    "link_day",
    "metadata_day",
    "available",
    "status",
    *VALUES,
    "directory_hash",
    "article_hash",
    "attachment",
    "file_hash",
    "taken",
)
DETAIL = ("石家庄", "河北", "江苏")


def expected(area):
    start, n = (date(2017, 2, 1), 110) if area in TOWNS else (date(2015, 1, 1), 135)
    return {add_months(start, i) for i in range(n)}


def reconcile(vals):
    if min(vals) <= 5 or abs(vals[0] - vals[1] - vals[2]) > 15:
        raise ValueError("unbalanced household section")
    if len(vals) == 5 and abs(vals[2] - vals[3] - vals[4]) > 15:
        raise ValueError("unbalanced long-term section")


def split(rows, area, col):
    labels = [tidy(r[0]) for r in rows]
    detailed = area in DETAIL
    names = (
        [
            "1.住户贷款",
            "（1）短期贷款",
            "消费贷款",
            "经营贷款",
            "（2）中长期贷款",
            "消费贷款",
            "经营贷款",
        ]
        if detailed
        else ["⒈住户贷款", "⑴短期贷款", "⑵中长期贷款"]
    )
    (i,) = [j for j, v in enumerate(labels) if v.endswith("住户贷款")]
    if labels[i : i + len(names)] != names:
        raise ValueError("unexpected household section")
    vals = []
    for row in rows[i : i + len(names)]:
        if type(row[col]) not in (int, float) or (
            area != "厦门" and any(v not in ("", None) for v in row[col + 1 :])
        ):
            raise ValueError("non-numeric or future column")
        vals.append(scaled(row[col], area))
    if detailed:
        reconcile(vals[1:4])
        del vals[2:4]
    reconcile(vals)
    return dict(zip(VALUES if detailed else VALUES[:3], vals, strict=True))


def parse(path, area, m):
    from python_calamine import CalamineWorkbook

    with CalamineWorkbook.from_path(str(path)) as wb:
        if area == "厦门":
            (rows,) = [
                s.to_python()
                for n in wb.sheet_names
                if (s := wb.get_sheet_by_name(n)).end is not None and s.end[1] == 3
            ]
            long = extract(rows, m)
            vals = split(rows, area, 2)
            if vals["long"] != long:
                raise ValueError("changed Xiamen extraction")
            return vals
        (name,) = [
            n
            for n in wb.sheet_names
            if "人民币" in n and (area != "江苏" or "江苏" in n)
        ]
        rows = wb.get_sheet_by_name(name).to_python()
    if (
        area == "石家庄"
        and tidy(rows[0][0]) != m[:4] + "年石家庄市金融机构(含外资）人民币存贷款表"
    ):
        raise ValueError("unexpected city or observation year")
    pos = columns(area, m, rows)
    if not pos or not any(
        tidy(x) == "单位：亿元" for r in rows[max(0, pos[0] - 2) : pos[0]] for x in r
    ):
        raise ValueError("bad period or unit")
    return split(rows, area, pos[1])


def city_rows(folder, area):
    host, section, pages = TOWNS[area]
    start = f"https://{host}.pbc.gov.cn/{host}/{section}/"
    suffix = (
        r"年?石家庄市金融(?:统计数据|机构（含外资）存贷款表)"
        if area == "石家庄"
        else r"厦门市金融机构存贷款主要项目表(?:\.|\.xls)?"
    )
    for i in range(1, pages + 1):
        directory = folder / f"{host}{i}.html"
        raw = directory.read_bytes()
        s = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
        for a in s.select("td.art_titjr a, td.art_titsj a, span.newslist_style a"):
            title = a.get_text(strip=True)
            match = re.fullmatch(r"(\d{4})年(\d{1,2})月" + suffix, title)
            if not match:
                continue
            first = date(int(match[1]), int(match[2]), 1)
            if first not in expected(area):
                continue
            m = str(first)[:7]
            listed = a.find_parent("td").get_text(strip=True)[-10:]
            k = a["href"].split("/")[-2]
            if not k.isdigit():
                raise ValueError("invalid article key")
            dated, h, url, stamp = article(
                folder, start, host, a["href"], title, k, area, m
            )
            if not url.startswith(f"https://{host}.pbc.gov.cn/") or Path(
                url
            ).suffix.lower() not in (".xls", ".xlsx"):
                raise ValueError("invalid attachment")
            path = folder / (host + "_" + k + Path(url).suffix.lower())
            day = max(link_date(k), link_date(url))
            meta = str(spreadsheet_day(path))
            latest = max(stamp, path.stat().st_mtime, directory.stat().st_mtime)
            yield dict(
                area=area,
                month=m,
                page=urljoin(start, a["href"]),
                listed=listed,
                dated=dated,
                link_day=day,
                metadata_day=meta,
                available=max(day, meta, dated, listed),
                status="ok",
                **parse(path, area, m),
                directory_hash=sha256(raw).hexdigest(),
                article_hash=h,
                attachment=url,
                file_hash=sha256(path.read_bytes()).hexdigest(),
                taken=datetime.fromtimestamp(latest, ZONE).isoformat(),
            )


def provincial(folder, p, book):
    for r in book.values():
        host = r["page"].split("/")[2].split(".")[0]
        k = r["page"].split("/")[-2]
        path = folder / (host + "_" + k + Path(r["attachment"]).suffix.lower())
        if sha256(path.read_bytes()).hexdigest() != r["file_hash"]:
            raise ValueError("changed provincial workbook")
        row = {key: r[key] for key in FIELDS if key in r and key not in VALUES}
        if r["status"] == "ok":
            vals = parse(path, p, r["month"])
            if vals["household"] != r["household"]:
                raise ValueError("provincial total drift")
            row.update(vals)
        yield dict(area=p, **row)


def render(folder):
    old = {
        r["observation_month"]: r
        for r in json.loads(_verified(LOCAL, LOCAL_SHA))["sources"]
    }
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    books = load()
    for area in sorted({*TOWNS, *books}):
        rows = list(
            city_rows(folder, area)
            if area in TOWNS
            else provincial(folder, area, books[area])
        )
        if sorted(r["month"] for r in rows) != sorted(
            str(m)[:7] for m in expected(area)
        ):
            raise ValueError("changed directory coverage")
        if area == "厦门":
            for r in rows:
                src = old[r["month"]]
                if (
                    r["page"],
                    r["attachment"],
                    r["file_hash"],
                    r["long"],
                    r["dated"],
                ) != (
                    src["source_url"],
                    src["attachment_url"],
                    src["attachment_sha256"],
                    src["rmb_long_hundredths_yi"],
                    src["published_at"][:10],
                ):
                    raise ValueError("changed Xiamen vintage")
        writer.writerows(sorted(rows, key=lambda r: r["month"]))
    return buf.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copies", type=Path, required=True)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    data = render(args.copies)
    if args.create:
        with (ROOT / OUTPUT).open("xb") as f:
            f.write(data)
    if (ROOT / OUTPUT).read_bytes() != data:
        raise ValueError("different loan ledger")
    print(sha256(data).hexdigest())
