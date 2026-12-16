"""Extract binary city mentions in newly disclosed projects, not sales or auction prices."""

import json
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from .run_city_regime import _verified
from .run_city_resale_origintrace import PANEL, read

SHEET = "docs/analysis/six-month/CITY_RESALE_LANDENTRY_SOURCES_20261216.json"
QUERY = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
HOST = "https://static.cninfo.com.cn/"
ZONE = timezone(timedelta(hours=8))
ISSUERS = {
    "vk": ("000002", "gssz0000002", "万科企业股份有限公司", "2012-01", 157),
    "cm": ("001979", "GD014107", "招商局蛇口工业区控股股份有限公司", "2016-03", 122),
}
PARENT = "city-resale-streakjoint-20261216-v2.json"
SHA = "cc2bdcc6a677e0c87a4bec0471255469193a6833e16b33e5ee42c9bfdb413544"


def cities():
    parent = json.loads(_verified(OUTPUT_ROOT / PARENT, SHA))
    groups = read(parent, PANEL)["initial"]["groups"]
    return sorted(groups["joint"] + groups["market16"])


def verify(p, url):
    meta = json.loads(p.with_suffix(".meta.json").read_bytes())
    stamp = datetime.fromisoformat(meta["retrieved"])
    if (
        meta["url"] != url
        or stamp.utcoffset() != ZONE.utcoffset(None)
        or stamp > datetime.now(ZONE)
        or stamp.date() <= date(2026, 4, 30)
    ):
        raise ValueError("unverified retrieval")
    return meta, _verified(p, meta["sha256"])


def catalog(root, tag, code, org, total):
    listings = []
    pages = []
    for i in range(1, (total + 29) // 30 + 1):
        meta, data = verify(root / f"{tag}{i}.json", QUERY)
        page = json.loads(data)
        if page["totalAnnouncement"] != total or len(page["announcements"]) != min(
            30, total - 30 * (i - 1)
        ):
            raise ValueError("incomplete listing")
        pages.append(meta)
        for row in page["announcements"]:
            d = (
                datetime.fromtimestamp(row["announcementTime"] / 1000, ZONE)
                .date()
                .isoformat()
            )
            ref = row["announcementId"]
            if (
                not re.fullmatch(r"[0-9]+", ref)
                or row["secCode"] != code
                or row["orgId"] != org
                or row["adjunctUrl"] != f"finalpage/{d}/{ref}.PDF"
                or not "2012-01-01" <= d <= "2026-04-30"
            ):
                raise ValueError("different project disclosure")
            title = re.sub("</?em>", "", row["announcementTitle"])
            listings.append((d, ref, title))
    if len({ref for _, ref, _ in listings}) != total:
        raise ValueError("duplicate listing")
    return pages, sorted(listings)


def document(root, day, ref, code, limit=None):
    from io import BytesIO

    from pypdf import PdfReader

    meta, data = verify(root / (ref + ".pdf"), HOST + f"finalpage/{day}/{ref}.PDF")
    book = PdfReader(BytesIO(data), strict=True)
    for key in ("/CreationDate", "/ModDate"):
        raw = book.metadata[key]
        match = re.match(r"(?:D:)?(\d{8})", raw)
        if not match or date.fromisoformat(match[1]) > date.fromisoformat(day):
            raise ValueError(("late PDF", ref, key))
    s = "".join(p.extract_text() for p in book.pages[:limit])
    s = re.sub(r"\s", "", s)
    if code not in s[:180] or len(s) < 160:
        raise ValueError(("wrong company", ref))
    return meta, s


def development(s, tag, day):
    if tag == "cm" and day == "2016-03-10":
        start = "2016年1-2月，公司新增1个项目"
    else:
        start = "披露以来"
    if start not in s:
        raise ValueError("missing disclosure boundary")
    a = s.split(start, 1)[1]
    end = r"物流地产是|三、新增物流|三、物流|特此公告|三、新增仓储|以上项目中|上述项目未来|此外，公司新增加?物流|公司新增物流地产项目"
    a = re.split(end, a, maxsplit=1)[0]
    if not a or ("项目" not in a and "地块" not in a):
        raise ValueError(("no project section", day))
    return a


def mentions(text, tag, names):
    # Numbered prose, city column, explicit locations. Do not map roads to cities.
    pattern = re.compile("|".join(map(re.escape, names)))
    found = set()
    for m in pattern.finditer(text):
        left = text[max(0, m.start() - 6) : m.start()]
        right = text[m.end() :]
        if re.match("路|街|大道|省", right):
            continue
        if (
            re.search(r"(?:[0-9][、．.]?|位于(?:..省)?)$", left)
            or tag == "cm"
            and (right.startswith("市") or left.endswith("权益。"))
        ):
            found.add(m.group())
    return sorted(found)


def extract(root):
    data = {}
    names = cities()
    for tag, (code, org, company, first, count) in ISSUERS.items():
        pages, items = catalog(root, tag, code, org, count)
        reports = {}
        for i, (day, ref, title) in enumerate(items):
            month = add_months(date.fromisoformat(first + "-01"), i)
            if day[:7] != str(month)[:7] or "销售及近期" not in title:
                raise ValueError(("gap in monthly project series", day))
            meta, s = document(root, day, ref, code)
            if company not in s or "销售及近期" not in s:
                raise ValueError(("wrong series", day))
            a = development(s, tag, day)
            reports[day] = {**meta, "title": title, "cities": mentions(a, tag, names)}
        data[tag] = {
            "stock": code + "," + org,
            "searchkey": "销售",
            "pages": pages,
            "reports": reports,
        }
    return data


def write(sheet, extractor):
    import sys

    body = (
        json.dumps(
            extractor(Path(sys.argv[1])), ensure_ascii=False, separators=(",", ":")
        )
        + "\n"
    ).encode()
    with (ROOT / sheet).open("xb") as f:
        f.write(body)
    print(sha256(body).hexdigest())


if __name__ == "__main__":
    write(SHEET, extract)
