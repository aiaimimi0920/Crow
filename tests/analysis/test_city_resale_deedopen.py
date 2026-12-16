import json
import os
import re
from datetime import date
from hashlib import sha256
from pathlib import Path

import pytest

from scripts.analysis.city_resale_deeddepth import events
from scripts.analysis.city_resale_deedopen import peers, records, timing


def test_wait_for_public_day_and_six_month_target():
    windows = [
        {"origin": f"2025-{m:02}-12", "issued_on": f"2025-{m:02}-12"}
        for m in range(5, 11)
    ]
    r = {"month": "2026-01", "posted": "2025-06-02", "years": 0}
    assert list(timing(r, windows, 0)) == [("2025-07-12", "C")]
    r.update(posted="2025-07-12")
    assert list(timing(r, windows, 0)) == [("2025-08-12", "C")]
    r.update(posted="2025-07-08")
    assert list(timing(r, windows, 7)) == [("2025-08-12", "C")]


def test_anniversary_not_rescheduled_if_late():
    windows = [
        {"origin": f"2024-{m:02}-12", "issued_on": f"2024-{m:02}-15"}
        for m in range(1, 13)
    ]
    r = {"month": "2022-08", "posted": "2024-02-15", "years": 2}
    assert list(timing(r, windows, 0)) == [("2024-07-12", "P"), ("2024-10-12", "D")]
    r["posted"] = "2022-07-22"
    assert next(timing(r, windows, 0)) == ("2024-02-12", "B")


def test_peer_choice_excludes_affected_and_opposite_calls():
    cells = {
        k: {"forecast_pct": {"A": v}, "forecast_sign": {"A": 1 if v > 0 else -1}}
        for k, v in zip("ABCDEF", (1, 1, 1, -1, 3, 8), strict=True)
    }
    assert peers(cells, list(reversed(cells)), {"A", "C"}, "A") == ["B", "E", "F"]


def test_panel():
    rows = records({"sources": {}})
    assert len(rows) == 26
    assert len({r["sha256"] for r in rows}) == 21
    assert sum(r["years"] == 0 for r in rows) == 9


@pytest.mark.skipif(
    not os.environ.get("CROW_DEEDOPEN_CACHE"), reason="requires original pages"
)
@pytest.mark.parametrize("transfer", [False, True])
def test_article_witnesses(transfer):
    from bs4 import BeautifulSoup

    base = Path(os.environ["CROW_DEEDOPEN_CACHE"])
    times = set()
    for p in base.glob("*.search"):
        data = p.read_text(encoding="utf-8").split("var docArr = ")[1]
        for e in json.JSONDecoder().raw_decode(data)[0]:
            times.add((e["url"].replace("http://", "https://"), e["pubtime"][:10]))
    doc = {"sources": {}}
    for r in events(doc, []) if transfer else records(doc):
        url = r["url"]
        p = base / (Path(url).stem + ".html")
        raw = p.read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        assert p.with_suffix(".time").read_text(encoding="utf8") == r["retrieved"]
        enc = "gb18030" if b"gb2312" in raw[:2000].lower() else "utf-8"
        tree = BeautifulSoup(raw.decode(enc, errors="replace"), "html.parser")
        (body,) = tree.select(".left_zw")
        assert chr(65533) not in body.get_text()
        assert r["city"] in tree.get_text()
        assert any(
            r["marker"] in "".join(p.get_text().split()) for p in body.select("p")
        )
        day = date.fromisoformat("-".join(url.split("/")[-3:-1]))
        assert day.strftime("%Y年%m月%d日") in tree.get_text()
        assert (url, r["posted"]) in times
        assert re.fullmatch("[0-9]{7,8}", p.stem)
