"""Confirm lost UTF-8 articles by raw digest and an independent parser."""

import json
import os
import re
from datetime import date
from hashlib import sha256
from pathlib import Path

import pytest

from scripts.analysis.city_resale_fundtext import DIGEST, RECOVERY, paragraphs


def sources():
    raw = (Path(__file__).resolve().parents[2] / RECOVERY).read_bytes()
    assert sha256(raw).hexdigest() == DIGEST
    return json.loads(raw)


@pytest.mark.skipif(
    not os.environ.get("CROW_BJFUNDING_CACHE"), reason="requires newspaper cache"
)
def test_original_batch_recovery_is_complete():
    base = Path(os.environ["CROW_BJFUNDING_CACHE"])
    manifest = sha256()
    seen = 0
    recovered = set()
    rejected = set()
    volumes = set()
    for path in sorted(base.glob("4-8-*.article")):
        stamp = path.with_suffix(".time").read_text(encoding="utf-8")
        if not stamp.startswith("2026-12-16T12:"):
            continue
        seen += 1
        raw = path.read_bytes()
        manifest.update(f"{path.name}:{sha256(raw).hexdigest()}\n".encode())
        if b"utf-8" not in raw[:2000].lower():
            assert "放款".encode() not in raw
            continue
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            code = path.stem.removeprefix("4-8-")
            try:
                body = paragraphs(raw)
            except ValueError:
                rejected.add(code)
                continue
            if any("放款" in s for s in body):
                recovered.add(code)
            if any("网签" in s for s in body):
                volumes.add(code)
    assert seen == 674
    assert (
        manifest.hexdigest()
        == "8cf663e07308039637213c3b2303733859d0e0c22b18bf12f2156231ee1d5d35"
    )
    assert rejected == {"4494787", "4535163", "9055787"}
    assert recovered == sources().keys()
    assert len(volumes) == 10 and "9314062" in volumes


@pytest.mark.skipif(
    not os.environ.get("CROW_BJFUNDING_CACHE"), reason="requires newspaper cache"
)
def test_recovered_pages():
    from bs4 import BeautifulSoup

    base = Path(os.environ["CROW_BJFUNDING_CACHE"])
    records = sources()
    assert len(records) == 86 and sum("speed" in r for r in records.values()) == 18
    for code, r in records.items():
        p = base / ("4-8-" + code + ".article")
        raw = p.read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        assert p.with_suffix(".time").read_text(encoding="utf-8") == r["retrieved"]
        with pytest.raises(UnicodeDecodeError):
            raw.decode("utf-8")
        assert "放款" not in raw.decode("gb18030", errors="replace")
        vs = paragraphs(raw)
        assert any("放款" in x for x in vs)
        tree = BeautifulSoup(raw.decode("utf-8", errors="replace"), "html.parser")
        (body,) = tree.select(".left_zw")
        assert chr(65533) not in body.get_text()
        assert (
            date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
            in tree.get_text()
        )
        if "speed" not in r:
            continue
        txt = r["speed"][1]
        assert any(txt in x for x in vs), code
        assert any("北京" in x for x in vs)
        assert any(txt in re.sub(r"\s+", "", q.get_text()) for q in body.select("p"))
