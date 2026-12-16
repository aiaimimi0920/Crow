"""Recheck the sealed manual transcription against the archived monthly articles."""

import json
import os
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pytest

SHEET = "docs/analysis/six-month/CITY_RESALE_GZSHARE_SOURCES_20261216.json"
DIGEST = "19dc1f8c8ded687b37a173570651f002fc30d1ad743088363fe0a6e85da10752"


def months():
    data = (Path(__file__).parents[2] / SHEET).read_bytes()
    assert sha256(data).hexdigest() == DIGEST
    return json.loads(data)


def test_sealed_months():
    data = months()
    assert len(data) == len({r["sha256"] for r in data.values()}) == 34
    assert sum(r["explicit"] for r in data.values()) == 29
    for m, r in data.items():
        d = datetime.fromisoformat(r["published"])
        assert m + "-25" <= r["published"] < r["retrieved"][:10]
        assert 0 <= (d - datetime.fromisoformat(m + "-25")).days <= 10
        assert (
            datetime.fromisoformat(r["retrieved"]).utcoffset().total_seconds() == 28800
        )
        assert re.fullmatch(
            "https://www[.]chinanews[.]com[.]cn/(cj|dwq)"
            + d.strftime("/%Y/%m-%d/")
            + "[0-9]+[.]shtml",
            r["url"],
        )
        assert re.fullmatch("[?0+-]{4}", r["shares"])
        assert (
            r["bp"] is None
            or len(r["bp"]) == 2
            and all(type(x) is int and x > -10000 for x in r["bp"])
        )


def bins(paragraphs):
    # Only explicit month-on-month descriptions in the composition paragraph.
    result = ["?"] * 4
    for p in paragraphs:
        if "占比" not in p and "所占" not in p:
            continue
        p = p.replace("平方米", "").replace("—", "至").replace("-", "至")
        if not re.search("60至90|90至120|120至144|144及?以上", p):
            continue
        for line in p.split("。"):
            if "环比" not in line:
                continue
            for clause in re.split("[，；]", line):
                targets = [
                    j
                    for j, s in enumerate(
                        ("60至90", "90至120", "120至144", "144及?以上")
                    )
                    if re.search(s, clause)
                ]
                if "其余面积区间" in clause:
                    targets = [j for j, v in enumerate(result) if v == "?"]
                if not targets:
                    continue
                rises = bool(re.search("增长|回升|上涨|递增", clause))
                falls = bool(re.search("下降|下滑|回落", clause))
                if not (rises or falls or "持平" in clause):
                    continue
                assert not (rises and falls)
                for j in targets:
                    result[j] = "+" if rises else "-" if falls else "0"
    return "".join(result)


def rates(pp):
    for p in pp:
        if not re.search(
            "二手住宅.*(宗|套).*面积|二手住宅.*(宗|套).*万平方米|二手住宅.*网签.*万平方米",
            p,
        ):
            continue
        found = re.search(
            r"环比[分别巨幅小大显著了]*(增长|下降|攀升|上涨)(?:了)?(\d+\.\d\d)%[和、](\d+\.\d\d)%",
            p,
        )
        if found:
            return [
                int(x.replace(".", "")) * (-1 if found[1] == "下降" else 1)
                for x in found.groups()[1:]
            ]
        pair = re.search(
            r"宗，环比大幅上涨(\d+\.\d\d)%.*网签面积.*环比大涨(\d+\.\d\d)%", p
        )
        if pair:
            return [int(x.replace(".", "")) for x in pair.groups()]
    return None


@pytest.mark.skipif(
    "CROW_GZSHARE_CACHE" not in os.environ, reason="requires original pages"
)
def test_articles():
    from lxml.html import fromstring

    cache = Path(os.environ["CROW_GZSHARE_CACHE"])
    errors = []
    for m, r in months().items():
        f = cache / r["url"].split("/")[-1]
        raw = f.read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        assert json.loads(f.with_suffix(".json").read_bytes()) == [
            r["url"],
            r["retrieved"],
            r["sha256"],
        ]
        tree = fromstring(raw.decode("utf8", errors="replace"))
        (stamp,) = tree.xpath(
            '//*[@class="left_time" or @class="left-time" or @class="content_left_time"]'
        )
        assert (
            datetime.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
            in stamp.text_content()
        )
        (block,) = tree.xpath('//*[contains(@class,"left_zw")]')
        pp = [
            "".join(p.text_content().split())
            for p in block.xpath(".//p")
            if not re.search("上海|佛山|金华|淮安", p.text_content())
        ]
        body = "".join(pp)
        assert all(w in body for w in ("广州市房地产中介协会", "二手住宅", "网签"))
        month = int(m[5:])
        assert str(month) + "月" in body
        pattern = rf"(?<!\d){(month - 2) % 12 + 1}月26日至(?:{m[:4]}年)?{month}月25日"
        assert bool(re.search(pattern, body)) == r["explicit"], m
        got = (bins(pp), rates(pp))
        if got != (r["shares"], r["bp"]):
            errors.append((m, got, r["shares"], r["bp"]))
    assert not errors, str(errors)
