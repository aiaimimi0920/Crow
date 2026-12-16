"""Verify registration, precision, and original publication evidence."""

import json
import os
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pytest

SHEET = "docs/analysis/six-month/CITY_RESALE_FUNDFILL_SOURCES_20261216.json"
DIGEST = "0e1b0641233ff1508a8e4fcc4d23e98e7c8f7d826093db0e1e6dadb282cd92a5"


def sources():
    data = (Path(__file__).resolve().parents[2] / SHEET).read_bytes()
    assert sha256(data).hexdigest() == DIGEST
    return json.loads(data)


def test_precision_and_dates():
    rows = sources()
    assert len(rows) == len({r["month"] for r in rows.values()}) == 12
    assert len({r["sha256"] for r in rows.values()}) == 12
    for code, r in rows.items():
        m = r["month"]
        day = r["published"]
        assert m < day[:7] < r["retrieved"][:7]
        assert r["url"].endswith("/" + day.replace("-", "/", 1) + "/" + code + ".shtml")
        assert "二手住宅" in r["anchor"] and "网签" in r["anchor"]
        assert str(r["units"]) + "套" in r["anchor"]
        n = r["permille"]
        if n is not None:
            assert f"{abs(n) / 10:.1f}%" in r["anchor"]
            assert re.search("下跌|下降" if n < 0 else "上涨|增长|上升", r["anchor"])


@pytest.mark.skipif(
    not os.environ.get("CROW_BJFUNDING_CACHE"), reason="requires newspaper cache"
)
def test_article_witnesses():
    from lxml import html

    base = Path(os.environ["CROW_BJFUNDING_CACHE"])
    for k, r in sources().items():
        p = base / ("4-8-" + k + ".article")
        raw = p.read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        assert p.with_suffix(".time").read_text(encoding="utf-8") == r["retrieved"]
        enc = "utf-8" if b"utf-8" in raw[:1600].lower() else "gb18030"
        tree = html.fromstring(raw.decode(enc, errors="replace"))
        day = datetime.fromisoformat(r["published"])
        assert day.strftime("%Y年%m月%d日") in tree.text_content()
        lines = [
            re.sub(r"\s+", "", p.text_content())
            for p in tree.xpath("//p")
            if not re.search("上海|佛山|淮安|金华", p.text_content())
        ]
        assert any(r["anchor"] in x for x in lines), k
        assert any(str(int(r["month"][5:])) + "月" in x for x in lines)
        assert any("北京" in x for x in lines)
