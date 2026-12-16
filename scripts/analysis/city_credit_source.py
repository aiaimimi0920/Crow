"""Extract only nationwide RMB household medium/long-term flows from PBC releases."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.contracts import add_months

from .market_release_2026 import BEIJING

ROOT = "https://www.pbc.gov.cn/diaochatongjisi/116219/116225/"
EXTRA = (
    "https://www.pbc.gov.cn/goutongjiaoliu/113456/113469/2025092212554572702/index.html"
)
ATTACHMENT = "/eportal/fileDir/image_public/UserFiles/goutongjiaoliu/upload/File/2011年5月金融统计数据报告(1).pdf"
PDF_URL = urljoin(ROOT, quote(ATTACHMENT, safe="/()"))
PDF_SHA = "e8f804586c187d7d2d5a7e90a9663105983f9f109aad938413e78e3678bb62b8"
UNSPLIT_SHA = "15f13e3181bf3be208a0a40ab43a8f3b4a649e1fd91f100b5ea814e5602b541b"
Q1_SHA = "80fcb8b3c84a90c74859e7cbda759d4adbf0b65b7462231ce3d9d1162d4dbc27"
TITLE = re.compile(
    r"(20[0-9]{2})年(一季度|上半年|前三季度|[1-9]月|1[012]月)?金融统计数据报告"
)
LABELS = {
    "一季度": 3,
    "上半年": 6,
    "前三季度": 9,
    "全年": 12,
    "前两个月": 2,
    "前四个月": 4,
    "前五个月": 5,
    "前七个月": 7,
    "前八个月": 8,
    "前十个月": 10,
    "前十一个月": 11,
}
PERIOD = re.compile(
    r"(当月|[0-9]{1,2}月份?|20[0-9]{2}年|"
    + "|".join(LABELS)
    + r"),?人民币(?:各项)?贷款(?:累计)?(?:增加|减少)[^。]{1,70}。$"
)
AMOUNT = r"(?:累计)?(?:增加|减少)[0-9]+(?:\.[0-9]+)?万?亿元"
HOUSEHOLD = re.compile(
    rf"分部门看[,:](?:居民户|住户(?:部门)?)贷款{AMOUNT},(?:同比[多少]增[0-9]+万?亿元,)?"
    rf"其中,短期贷款{AMOUNT},中长期贷款(?:累计)?(增加|减少)([0-9]+(?:\.[0-9]+)?)(万?亿元);"
)


def month_of(title: str) -> str:
    match = TITLE.fullmatch(title.strip())
    if not match:
        raise ValueError("unexpected PBC report title")
    label = match[2] or "全年"
    month = LABELS[label] if label in LABELS else int(label[:-1])
    return f"{match[1]}-{month:02d}"


def directory(raw: bytes) -> dict[str, str]:
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    links = {}
    for e in page.select('a[istitle="true"]'):
        title = e.get_text().strip()
        if not TITLE.fullmatch(title):
            continue
        month = month_of(title)
        href = str(e.get("href") or "")
        if (
            not re.fullmatch(
                r"/diaochatongjisi/116219/116225/[a-f0-9]{6,32}/index\.html", href
            )
            or month in links
        ):
            raise ValueError("ambiguous PBC directory entry")
        links[month] = urljoin(ROOT, href)
    if not links:
        raise ValueError("no PBC reports in directory")
    return links


def _basis(prefix: str, month: str, digest: str) -> str:
    match = PERIOD.search(prefix[-105:])
    if not match:
        # The 2010 Q1 release states the RMB total before the balance paragraph.
        if month == "2010-03" and digest == Q1_SHA:
            return "ytd"
        raise ValueError(f"{month}: unclear RMB flow period")
    tag = match[1]
    n = int(month[-2:])
    if tag in ("当月", f"{n}月份", f"{n}月"):
        return "monthly"
    if LABELS.get(tag) == n or (n == 12 and tag == month[:4] + "年"):
        return "ytd"
    raise ValueError(f"{month}: inconsistent flow month")


def _amount(action: str, number: str, unit: str) -> dict:
    value = Decimal(number)
    scale = 10000 if unit == "万亿元" else 1
    step = Decimal(1).scaleb(-len(number.partition(".")[2])) * scale
    if step < 1 or value > 1000000:
        raise ValueError("unexpected credit precision or amount")
    return {
        "text": action + number + unit,
        "flow_yi": int(value * scale) * (1 if action == "增加" else -1),
        "tick_yi": int(step),
    }


def extract(raw: bytes, month: str, attachment: bytes | None = None) -> dict:
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    digest = sha256(raw).hexdigest()
    titles = [str(m.get("content")) for m in page.select('meta[name="ArticleTitle"]')]
    headings = [h.get_text().strip() for h in page.select("h2") if h.get_text().strip()]
    if len(titles) != 1 or titles != headings or month_of(titles[0]) != month:
        raise ValueError(f"{month}: conflicting report title")
    dates = [str(m.get("content")) for m in page.select('meta[name="PubDate"]')]
    body = page.get_text()
    stamps = re.findall(
        r"(?<![0-9])[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}",
        body,
    )
    if len(stamps) != 1 or dates != [stamps[0][:10]]:
        raise ValueError(f"{month}: conflicting PBC timestamps")
    published = datetime.fromisoformat(stamps[0]).replace(tzinfo=BEIJING)
    if published.date().replace(day=1) != add_months(
        date.fromisoformat(month + "-01"), 1
    ):
        raise ValueError("not a next-month release")
    text = unicodedata.normalize(
        "NFKC", re.sub(r"\s+", "", body.partition(stamps[0])[2])
    )
    result = {
        "observation_month": month,
        "snapshot_sha256": digest,
        "published_at": published.isoformat(),
    }
    if month == "2011-05":
        if (
            [a.get("href") for a in page.select('a[href*=".pdf"]')] != [ATTACHMENT]
            or attachment is None
            or sha256(attachment).hexdigest() != PDF_SHA
        ):
            raise ValueError("different 2011-05 attachment")
        # Manual transcription, official attachment page 1, section II, household line.
        return {
            **result,
            "attachment_sha256": PDF_SHA,
            "attachment_url": PDF_URL,
            "flows": {"monthly": _amount("增加", "1263", "亿元")},
        }
    if month == "2022-04" and digest == UNSPLIT_SHA:
        return {**result, "flows": {}, "reason": "purpose_breakdown_not_term"}
    flows = {}
    for m in HOUSEHOLD.finditer(text):
        basis = _basis(text[: m.start()], month, digest)
        if basis in flows:
            raise ValueError("duplicate household term amount")
        flows[basis] = _amount(m[1], m[2], m[3])
    if not flows or len(flows) != len(
        re.findall(r"分部门看[,:](?:居民户|住户(?:部门)?)贷款", text)
    ):
        raise ValueError(f"{month}: missing or ambiguous household flow")
    return {**result, "flows": flows}
