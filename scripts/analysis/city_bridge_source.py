"""Extend the pinned four-city size index by six months, requiring both June reprints."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_breadth_source import BANDS, PREVIOUS, PREVIOUS_SHA
from .city_precision_source import extract
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BRIDGE_PROTOCOL_20261212.md"
PROTOCOL_SHA = "54b82b256fe5157ea8503b016d34648e3d30627cb99778dba36c2320bc5b521b"
MONTHS = tuple(f"2013-{i:02}" for i in range(1, 7))
JUNE_HOSTS = ("jingji.cntv.cn", "finance.sina.com.cn")


def _january(raw: bytes) -> dict:
    page = Tables()
    page.feed(raw.decode("utf-8-sig"))
    page.close()
    if "环比以上月价格为100" not in page.text:
        raise ValueError("unverified January unit")
    parts: dict[str, list[list[str]]] = {}
    result: dict[str, dict[str, float]] = {k: {} for k in BANDS}
    for _, rows in page.tables:
        if not rows or len(rows[0]) != 1:
            continue
        title = re.fullmatch(
            "表5：2013年1月70个大中城市二手住宅分类价格指数（([一二])）", rows[0][0]
        )
        if title is None:
            continue
        part = title[1]
        if part in parts:
            if parts[part] != rows:
                raise ValueError("conflicting split tables")
            continue
        parts[part] = rows
        if rows[1:3] != [["城市", *BANDS], ["环比", "同比", "定基"] * 3]:
            raise ValueError("unexpected January size columns")
        wanted = ("北京", "武汉") if part == "一" else ("温州", "宜昌")
        for r in rows[3:]:
            if not r or r[0] not in TRAIN_CITIES:
                continue
            city = r[0]
            if city not in wanted or len(r) != 10 or city in result[BANDS[0]]:
                raise ValueError("unexpected split city or columns")
            for band, token in zip(BANDS, r[1::3], strict=True):
                if (
                    not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", token)
                    or float(token) <= 0
                ):
                    raise ValueError("invalid January monthly index")
                result[band][city] = float(token)
    if set(parts) != {"一", "二"} or set(result[BANDS[0]]) != set(TRAIN_CITIES):
        raise ValueError("incomplete January split table")
    return result


def decode(raw: bytes, month: str, host: str, digest: str) -> dict:
    if sha256(raw).hexdigest() != digest:
        raise ValueError("source bytes differ from original")
    if month == MONTHS[0]:
        return _january(raw)
    if host == JUNE_HOSTS[1]:
        raw = raw.decode("gb18030").encode("utf-8")
    page = Tables()
    page.feed(raw.decode("utf-8-sig"))
    page.close()
    title = f"表5：2013年{int(month[-2:])}月70个大中城市二手住宅分类价格指数"
    if not any(ctx.endswith(title) for ctx, _ in page.tables):
        raise ValueError("missing expected Table 5")
    return extract(raw, month, sha256(raw).hexdigest())


def _read(url: str, cache: Path | None, name: str) -> bytes:
    if cache is None:
        with urlopen(url, timeout=60) as response:
            if response.url != url:
                raise ValueError("unexpected redirect")
            raw = response.read(5_000_001)
    else:
        path = cache / name
        if path.resolve().parent != cache.resolve():
            raise ValueError("outside source cache")
        with path.open("rb") as stream:
            raw = stream.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError("oversized bulletin")
    return raw


def collect(s: dict, cache: Path | None) -> dict:
    month = s["observation_month"]
    evidence = s["evidence"]
    hosts = JUNE_HOSTS if month == MONTHS[-1] else ("www.stats.gov.cn",)
    if (
        month not in MONTHS
        or tuple(urlsplit(e["url"]).netloc for e in evidence) != hosts
    ):
        raise ValueError("invalid set of pinned pages")
    if max(e["public_by_day"] for e in evidence) != s["public_by_day"]:
        raise ValueError("premature public date")
    copies = []
    for i, (host, e) in enumerate(zip(hosts, evidence, strict=True)):
        if urlsplit(e["url"]).scheme != "https":
            raise ValueError("expected secure official or reprint URL")
        raw = _read(e["url"], cache, f"{month}-{i}.html")
        copies.append(decode(raw, month, host, e["sha256"]))
    if copies[0] != copies[-1]:
        raise ValueError("June reprints disagree")
    return {
        "observation_month": month,
        "public_by_day": s["public_by_day"],
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "kind": s["kind"],
        "evidence": evidence,
        "bands": copies[0],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    sources = [
        collect(s, args.cache)
        for s in prior["sources"]
        if s["observation_month"] in MONTHS
    ]
    if tuple(s["observation_month"] for s in sources) != MONTHS:
        raise ValueError("six consecutive bulletins required")
    result = {
        "kind": "four_city_first_half_2013_resale_sizes_v1",
        "basis": "previous_month_equals_100",
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "historical_vintage_verified": False,
        "sources": sources,
    }
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, len(sources), sha256(text.encode()).hexdigest())


if __name__ == "__main__":
    main()
