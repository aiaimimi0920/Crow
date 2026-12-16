"""National PBC depositor survey: four next-quarter housing-price responses."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from .market_release_2026 import BEIJING
from .run_city_credit_source import read
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_EXPECTATIONS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "d773be62e28a2c6b4ad3d4f1eccf6d01351a41b305083df44e0aab89b0e4850d"
INDEX = "https://www.pbc.gov.cn/diaochatongjisi/116219/116227/"
QUARTERS = tuple(f"{i // 4}Q{i % 4 + 1}" for i in range(2013 * 4 + 3, 2026 * 4))
TITLE = re.compile(r"(20[0-9]{2})年第([一二三四1234])季度城镇储户问卷调查报告")
SHARE = r"([0-9]{1,3}(?:\.[0-9])?)%的居民"
QUESTION = re.compile(
    f"对下季房价,{SHARE}预期“上涨”,{SHARE}预期“基本不变”,"
    f"{SHARE}预期“下降”,{SHARE}“看不准”。"
)
LABELS = ("up", "flat", "down", "unsure")
# These PDFs paint overlapping text. Never infer whether a repeated digit is real.
VISUAL = {
    "2014Q3": (
        "1d15624894d715bf3afa93e95f538c767e5830338a22dade9f4a6347be7ad899",
        (192, 516, 158, 134),
    ),
    "2015Q1": (
        "f5fb2eeb394bf742a545417e54d2e5379c76112b60b9829f444791d6ad4008f4",
        (156, 529, 178, 137),
    ),
}
SPLIT_SHA = "e61ec4d9da43e26ad9ae43eb354472bf9c3c4a86b395fa28ccbbf35361cc9244"


def quarter(title: str) -> str:
    m = TITLE.fullmatch(title)
    if not m:
        raise ValueError("not a national survey title")
    n = m[2] if m[2].isdigit() else str("一二三四".index(m[2]) + 1)
    return f"{m[1]}Q{n}"


def directory(raw: bytes) -> dict:
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    links = {}
    for a in page.select('a[istitle="true"]'):
        title = a.get_text(strip=True)
        if not TITLE.fullmatch(title):
            continue
        k = quarter(title)
        if k not in QUARTERS:
            continue
        path = str(a.get("href", ""))
        cell = a.find_parent("td")
        dates = cell.select("span.hui12") if cell else []
        if (
            k in links
            or len(dates) != 1
            or not re.fullmatch(
                r"/diaochatongjisi/116219/116227/[0-9a-f]{6,32}/index\.html", path
            )
        ):
            raise ValueError("unexpected PBC survey listing")
        links[k] = (urljoin(INDEX, path), dates[0].get_text(strip=True))
    return links


def attachment(raw: bytes, k: str, day: str) -> tuple[str, datetime]:
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    if not page.title or quarter(page.title.get_text(strip=True)) != k:
        raise ValueError("unexpected PBC survey period")
    times = re.findall(
        r"20\d\d-\d\d-\d\d \d\d:\d\d:\d\d", page.get_text(" ", strip=True)
    )
    if len(times) != 1 or times[0][:10] != day:
        raise ValueError("directory and release time disagree")
    stamp = datetime.fromisoformat(times[0]).replace(tzinfo=BEIJING)
    paths = [str(a["href"]) for a in page.select('a[href$=".pdf" i]')]
    if len(paths) != 1 or not re.fullmatch(
        r"/(?:diaochatongjisi|eportal)/[a-zA-Z0-9/一-鿿()_-]+\.(?i:pdf)", paths[0]
    ):
        raise ValueError("ambiguous or external attachment")
    return urljoin(INDEX, quote(paths[0], safe="/()")), stamp


def extract(text: str, k: str, digest: str) -> dict:
    title = TITLE.search(text[:160])
    if not title or quarter(title[0]) != k:
        raise ValueError("PDF quarter mismatch")
    if k == "2014Q1":
        if digest != SPLIT_SHA:
            raise ValueError("changed cross-page PDF")
        text = re.sub(
            r"图3:当期就业感受指数与未来就业预期指数.*?WWW\.PBC\.GOV\.CN3(?=预期“下降”)",
            "",
            text,
        )
    matches = QUESTION.findall(text)
    if len(matches) != 1 or text.count("对下季房价") != 1:
        raise ValueError(f"{k}: missing or ambiguous price question")
    tenths = [int(Decimal(x) * 10) for x in matches[0]]
    if max(tenths) > 1000 or abs(sum(tenths) - 1000) > 2:
        raise ValueError("inconsistent survey shares")
    return dict(zip(LABELS, tenths, strict=True))


def decode(raw: bytes, k: str) -> dict:
    digest = sha256(raw).hexdigest()
    if k in VISUAL:
        pin, values = VISUAL[k]
        if pin != digest:
            raise ValueError("changed visually transcribed PDF")
        return dict(zip(LABELS, values, strict=True))
    reader = import_module("pypdf").PdfReader(BytesIO(raw))
    text = "".join(p.extract_text() for p in reader.pages)
    return extract("".join(unicodedata.normalize("NFKC", text).split()), k, digest)


def collect(cache: Path | None) -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    links: dict = {}
    pages = []
    for i in range(1, 9):
        url = INDEX + ("index.html" if i == 1 else f"11874-{i}.html")
        page = read(cache, f"idx{i}.html", url)
        batch = directory(page)
        if links.keys() & batch.keys():
            raise ValueError("duplicate survey quarter")
        links.update(batch)
        pages.append({"url": url, "sha256": sha256(page).hexdigest()})
    if set(links) != set(QUARTERS):
        raise ValueError("incomplete national survey calendar")
    rows = []
    for key in QUARTERS:
        url, day = links[key]
        html = read(cache, key + ".html", url)
        pdf_url, stamp = attachment(html, key, day)
        pdf = read(cache, key + ".pdf", pdf_url)
        shares = decode(pdf, key)
        now = datetime.now(BEIJING)
        if stamp > now:
            raise ValueError("future survey")
        rows.append(
            {
                "quarter": key,
                "published_at": stamp.isoformat(),
                "input_available_at": now.isoformat(),
                "url": url,
                "sha256": sha256(html).hexdigest(),
                "pdf_url": pdf_url,
                "pdf_sha256": sha256(pdf).hexdigest(),
                "method": "visual_page_2" if key in VISUAL else "text",
                "tenths_pct": shares,
            }
        )
    return {
        "kind": "pbc_national_next_quarter_price_expectations_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "historical_vintage_verified": False,
        "pypdf": version("pypdf"),
        "pages": pages,
        "sources": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    result = collect(args.cache)
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, len(result["sources"]), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
