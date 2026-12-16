"""Reproduce the numeric inventory from local Eastmoney catalogs and HTML pages."""

import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

ZONE = timezone(timedelta(hours=8))
COLUMNS = ("basket", "area", "yoy", "flow", "end", "listings", "supply", "price", "ask")
NUMBER = r"([0-9]+(?:\.[0-9]+)?)"
CHANGE = r"([+-][0-9]+(?:\.[0-9]+)?)%"
SECTION = re.compile(
    r"二手房成交及挂牌：上周(?:重点)?(10|12|20)城二手房成交面积为[^。%]+%。?"
    rf"(?:重点)?\1城近四周平均成交面积为{NUMBER}万方，同比{CHANGE}，?环比{CHANGE}。?"
    rf"截至([0-9]{{4}}/[0-9]{{1,2}}/[0-9]{{1,2}})全国城市二手房出售挂牌量指数为{NUMBER}，?环比{CHANGE}，?"
    rf"挂牌价指数为{NUMBER}，环比{CHANGE}。"
)


def extract(text):
    if "二手房成交及挂牌" not in text and "出售挂牌量指数" not in text:
        return {"status": "no_section"}
    match = SECTION.search(text)
    if (
        not match
        or text.count("二手房成交及挂牌") != 1
        or text.count("出售挂牌量指数") != 1
    ):
        raise ValueError("review ambiguous resale section")
    fields = dict(zip(COLUMNS, match.groups(), strict=True))
    fields["end"] = date(*map(int, fields["end"].split("/"))).isoformat()
    return fields


def page(info, path):
    code = info["infoCode"]
    raw = path.read_bytes()
    body = raw.decode("utf-8")
    z = json.JSONDecoder().raw_decode(body.split("var zwinfo=", 1)[1].lstrip())[0]
    nodes = BeautifulSoup(body, "html.parser").select(".ctx-content")
    if len(nodes) != 1 or z["info_code"] != code or z["company_code"] != "80036717":
        raise ValueError("different report identity")
    text = "".join(nodes[0].get_text().split())
    if not text or text != "".join(z["notice_content"].split()):
        raise ValueError("different visible content")
    link = re.fullmatch(
        rf"https://pdf\.dfcfw\.com/pdf/H3_{code}_1\.pdf\?([0-9]{{13}})\.pdf",
        z["attach_url"],
    )
    if not link:
        raise ValueError("unexpected attachment")
    listed, notice, entered = [
        datetime.fromisoformat(x).date()
        for x in (info["publishDate"], z["notice_date"], z["eitime"])
    ]
    linked = datetime.fromtimestamp(int(link[1]) / 1000, ZONE).date()
    visible = max(listed, notice, entered, linked)
    acquired = datetime.fromtimestamp(path.stat().st_mtime, ZONE)
    if acquired.date() <= visible:
        raise ValueError("review acquisition day")
    fields = extract(text)
    if "end" in fields:
        age = (min(listed, notice) - datetime.fromisoformat(fields["end"]).date()).days
        fields["status"] = "valid" if 0 <= age <= 28 else "bad_date"
    return dict(
        code=code,
        listed=listed,
        notice=notice,
        entered=entered,
        linked=linked,
        visible=visible,
        acquired=acquired.isoformat(),
        sha256=sha256(raw).hexdigest(),
        **fields,
    )


def inventory(folder: Path):
    seen = set()
    rows = []
    for year in range(2021, 2027):
        catalog = json.loads((folder / f"{year}.json").read_bytes())
        for info in catalog:
            day = datetime.fromisoformat(info["publishDate"]).date()
            if (
                day.year != year
                or info["industryCode"] != "451"
                or info["orgCode"] != "80036717"
            ):
                raise ValueError("different catalog")
            if not "2021-06-01" <= str(day) <= "2026-04-11":
                continue
            code = info["infoCode"]
            if not re.fullmatch("AP[0-9]{18}", code) or code in seen:
                raise ValueError("invalid or duplicate code")
            seen.add(code)
            rows.append(page(info, folder / (code + ".html")))
    if len(rows) != 116:
        raise ValueError("changed inventory")
    return sorted(rows, key=lambda x: (x["listed"], x["code"]))


def write(folder, output):
    rows = inventory(folder)
    header = (
        "code",
        "listed",
        "notice",
        "entered",
        "linked",
        "visible",
        "acquired",
        "sha256",
        "status",
        *COLUMNS,
    )
    with output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
