"""Verify the frozen snippets against dated primary bytes, not search summaries."""

import json
import os
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

import pytest

SHEET = "docs/analysis/six-month/CITY_RESALE_BJFUNDING_SOURCES_20261216.json"
DIGEST = "7d13b04120940297988829803090c13131eb3a73ee1ea95d701f63cbb95586de"


def sources():
    raw = (Path(__file__).resolve().parents[2] / SHEET).read_bytes()
    assert sha256(raw).hexdigest() == DIGEST
    return json.loads(raw)


def test_dated_input():
    table = sources()
    assert len(table) == 47
    assert len({r["sha256"] for r in table.values()}) == 47
    assert sum("speed" in r for r in table.values()) == 30
    assert len({r["volume"][0] for r in table.values() if "volume" in r}) == 20
    for key, r in table.items():
        assert key.isdecimal() and r["url"].endswith(
            "/" + r["published"].replace("-", "/", 1) + "/" + key + ".shtml"
        )
        got = datetime.fromisoformat(r["retrieved"])
        assert got.isoformat().endswith("+08:00") and str(got.date()) > r["published"]


@pytest.mark.skipif(
    not os.environ.get("CROW_BJFUNDING_CACHE"), reason="requires newspaper cache"
)
def test_article_witnesses():
    from lxml import html

    base = Path(os.environ["CROW_BJFUNDING_CACHE"])
    for key, r in sources().items():
        p = base / ("4-8-" + key + ".article")
        raw = p.read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        assert p.with_suffix(".time").read_text(encoding="utf-8") == r["retrieved"]
        enc = "utf-8" if b"utf-8" in raw[:1600].lower() else "gb18030"
        tree = html.fromstring(raw.decode(enc, errors="replace"))
        day = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
        assert day in tree.text_content()
        lines = [
            re.sub(r"\s+", "", x.text_content())
            for x in tree.xpath("//p")
            if not re.search("上海|佛山|淮安|金华", x.text_content())
        ]
        if "speed" in r:
            h, marker = r["speed"]
            assert any(marker in x for x in lines), key
            if h:
                assert re.search(
                    "加快|提高|提速|快了|缩短"
                    if h > 0
                    else "拉长|延长|放慢|减慢|趋缓|变缓",
                    marker,
                )
            else:
                assert "变化" in marker
        if "volume" in r:
            period, n, _, marker = r["volume"]
            assert any(marker in x for x in lines), key
            assert any("伟嘉安捷" in x for x in lines), key
            assert str(abs(n)) + "%" in marker
            assert re.search("涨|增" if n > 0 else "降|跌|下滑", marker)
            assert any(str(int(period[-2:])) + "月" in x for x in lines)
