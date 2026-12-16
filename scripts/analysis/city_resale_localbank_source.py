"""Bind a double-read transcription to the Wuhan statistics bureau originals."""

import argparse
import csv
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from .market_release_2026 import BEIJING
from .run_city_regime import _verified

BASE = "https://tjj.wuhan.gov.cn/zfxxgk/fdzdgknr/tjsj/"
MANIFEST = "docs/analysis/six-month/wuhan-bank-20261214.csv"
MANIFEST_SHA = "9caacb272546df902329bcf2cf223e7a4076beadd507bead9facb547a5af20e5"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALBANK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "aa966cf29ed76f7cee3d44c2a51454f9a8462165059dc259df35f059c5872f82"


def parse(raw, url, month):
    page = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    period = date.fromisoformat(month + "-01")
    name = f"{period.year}年1-{period.month}月武汉市国民经济主要指标"
    (pub,) = page.select("meta[name=PubDate]")
    stamp = datetime.strptime(pub["content"], "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=BEIJING
    )
    body = page.get_text(strip=True)
    (img,) = page.select("img[src*=W0]")
    src = img["src"]
    if (
        name not in body
        or "发布日期：" + pub["content"] not in body
        or not re.fullmatch(r"\./W0\d{20}(?:_ORIGIN)?\.(?:png|jpg)", src)
        or not re.fullmatch(re.escape(BASE) + r"\d{6}/t\d{8}_\d+\.shtml", url)
        or stamp.date().replace(day=1) <= period
    ):
        raise ValueError(f"unmatched Wuhan release: {month}")
    day = max(
        stamp.date(),
        date.fromisoformat(url.split("/t")[-1][:8]),
        date.fromisoformat(src[4:12]),
    )
    return {
        "published_at": stamp.isoformat(),
        "public_by": str(day),
        "image_url": urljoin(url, src),
    }


def collect(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    data = _verified(ROOT / MANIFEST, MANIFEST_SHA).decode().splitlines()
    rows = []
    for r in csv.DictReader(data):
        m = r["month"]
        url = BASE + r["article"]
        article = _verified(
            cache / sha256(url.encode()).hexdigest(), r["article_sha256"]
        )
        info = parse(article, url, m)
        name = f"{m[:4]}年1-{int(m[-2:])}月" + Path(info["image_url"]).suffix
        _verified(cache / name, r["image_sha256"])
        amounts = {}
        for key in ("loan_hundredths_yi", "deposit_hundredths_yi"):
            if m in ("2020-02", "2020-03"):
                if r[key]:
                    raise ValueError("unusable balance")
                continue
            amounts[key] = int(r[key])
        rows.append(
            {
                **info,
                **amounts,
                "observation_month": m,
                "source_url": url,
                "snapshot_sha256": r["article_sha256"],
                "image_sha256": r["image_sha256"],
            }
        )
    return {
        "kind": "city_resale_localbank_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "manifest_sha256": MANIFEST_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "sources": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(collect(args.cache), ensure_ascii=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())
