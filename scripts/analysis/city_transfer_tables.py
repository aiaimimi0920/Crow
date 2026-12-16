"""Select only predeclared resale series from the pinned national bulletins."""

from __future__ import annotations

import re
from datetime import date
from hashlib import sha256

from src.analysis.six_month.city_reference import Tables, validate_header
from src.analysis.six_month.contracts import HOLDOUT_CITIES, TRAIN_CITIES

from .city_breadth_source import BANDS, _stride
from .city_precision_source import CN_TITLE, EN_TITLE, ENGLISH, NAMES, _chinese
from .city_size_fill_source import EN

GROUPS = {
    "north": ("天津", "沈阳", "青岛", "济南"),
    "southeast": ("广州", "深圳", "福州", "厦门"),
    "inland": ("成都", "重庆", "西安", "长沙"),
}
EXTERNAL = tuple(city for group in GROUPS.values() for city in group)
CITIES = (*TRAIN_CITIES, *EXTERNAL)
EN_MONTHS = {**ENGLISH, **{k: v + "2017" for k, v in EN.items()}}
EN_NAMES = {
    **NAMES,
    **dict(
        zip(
            (
                "Tianjin",
                "Shenyang",
                "Qingdao",
                "Jinan",
                "Guangzhou",
                "Shenzhen",
                "Fuzhou",
                "Xiamen",
                "Chengdu",
                "Chongqing",
                "Xi’an",
                "Changsha",
            ),
            EXTERNAL,
            strict=True,
        )
    ),
}
if len(set(CITIES)) != 16 or set(CITIES).intersection(HOLDOUT_CITIES):
    raise ValueError("transfer sample overlaps the frozen split")


def read_page(raw: bytes, digest: str) -> Tables:
    if sha256(raw).hexdigest() != digest:
        raise ValueError("changed bulletin bytes")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
    page = Tables()
    page.feed(text)
    page.close()
    return page


def index(token: str) -> float:
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", token) or float(token) <= 0:
        raise ValueError("invalid monthly index")
    return float(token)


def english(page: Tables, m: str, *, sizes: bool) -> list[list[str]]:
    if (
        "Citiesin" + EN_MONTHS[m] not in page.text
        or "ChainIndex:previousmonth=100" not in page.text
    ):
        raise ValueError(f"{m}: wrong English reference or unit")
    early = m < "2016-09"
    if sizes:
        header = [
            [EN_TITLE],
            ["TableV" if early else "TableVI"],
            ["Cities", "90m2andBelow", "90-144m2", "Above144m2"],
            ["M/M", "Y/Y", "FixedBase"] * 3,
            [""] * 10,
        ]
    else:
        label = "PriceIndicesofSecond-HandResidentialBuildings"
        title = "PriceIndicesofResidentialBuildings" if early else label
        header = [
            ["Sales" + title + "in70LargeandMedium-SizedCities"],
            ["TableIII" if early else "TableIV"],
            ["Cities", label] * 2,
            ["M/M", "Y/Y", "FixedBase"] * 2,
            [""] * 8,
        ]
    rows = [r[5:] for _, r in page.tables if r[:5] == header]
    if len(rows) != 1:
        raise ValueError(f"{m}: ambiguous English table")
    return rows[0]


def _market_cn(page: Tables, m: str) -> tuple[list[list[str]], int]:
    t = date.fromisoformat(m + "-01")
    number = (
        "3"
        if m < "2016-09"
        else "4"
        if m < "2018-01"
        else "23"
        if m < "2018-04"
        else "2"
    )
    name = "二手住宅价格指数" if m < "2018-01" else "二手住宅销售价格指数"
    title = re.compile(f"表[{number}][：:]{t.year}年{t.month}月70个大中城市{name}$")
    copies = []
    for ctx, rows in page.tables:
        if not rows:
            continue
        inline = len(rows[0]) == 1 and rows[0][0].startswith("表")
        if title.search(rows[0][0] if inline else ctx):
            copies.append(rows[int(inline) :])
    if not copies or any(r != copies[0] for r in copies):
        raise ValueError(f"{m}: missing or conflicting market table")
    rows = copies[0]
    if m >= "2018-01":
        return rows, validate_header(rows)
    if rows[:2] != [["城市", "二手住宅价格指数"] * 2, ["环比", "同比", "定基"] * 2]:
        raise ValueError("wrong market columns")
    if m <= "2013-09":
        if "环比以上月价格为100" not in page.text:
            raise ValueError("missing early unit")
        return rows[2:], 4
    base = "2010年=100" if m < "2016-01" else "2015年=100"
    if rows[2] not in (
        ["上月=100", y, base] * 2 for y in ("去年同月=100", "上年同月=100")
    ):
        raise ValueError("unexpected market unit")
    return rows[3:], 4


def market(page: Tables, m: str) -> dict[str, float]:
    en = m in EN_MONTHS
    rows, stride = (english(page, m, sizes=False), 4) if en else _market_cn(page, m)
    out = {}
    for r in rows:
        for i in (0, stride):
            if i >= len(r):
                continue
            city = EN_NAMES.get(r[i], "") if en else r[i]
            if city not in CITIES:
                continue
            if city in out or len(r) != 2 * stride:
                raise ValueError(f"{m}: ambiguous market city or width")
            out[city] = index(r[i + 1])
    if set(out) != set(CITIES):
        raise ValueError(f"{m}: incomplete market coverage")
    return out


def _parts(page: Tables, m: str) -> list[tuple[list[list[str]], int]]:
    if m in EN_MONTHS:
        return [(english(page, m, sizes=True), 3)]
    parts: dict[str, list[list[str]]] = {}
    for ctx, rows in page.tables:
        if not rows:
            continue
        inline = len(rows[0]) == 1 and rows[0][0].startswith("表")
        match = CN_TITLE.search(rows[0][0] if inline else ctx)
        if match is None:
            continue
        key = match[3] or "whole"
        body = rows[int(inline) :]
        if f"{match[1]}-{int(match[2]):02d}" != m or (
            key in parts and parts[key] != body
        ):
            raise ValueError(f"{m}: conflicting size tables")
        parts[key] = body
    if set(parts) not in ({"whole"}, {"一", "二"}):
        raise ValueError(f"{m}: missing size table")
    out = []
    for body in parts.values():
        if m == "2013-01":
            if "环比以上月价格为100" not in page.text or body[:2] != [
                ["城市", *BANDS],
                ["环比", "同比", "定基"] * 3,
            ]:
                raise ValueError("wrong January split columns")
            out.append((body[2:], 3))
        elif m < "2019-12":
            out.append((_chinese(page, m, body), 3))
        else:
            out.append((body[3:], _stride(body)))
    return out


def sizes(page: Tables, m: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {k: {} for k in BANDS}
    for rows, stride in _parts(page, m):
        for row in rows:
            if not row:
                continue
            city = EN_NAMES.get(row[0], "") if m in EN_MONTHS else row[0]
            if city not in CITIES:
                continue
            if city in out[BANDS[0]] or len(row) != 1 + 3 * stride:
                raise ValueError(f"{m}: duplicate size city or width")
            for band, token in zip(BANDS, row[1::stride], strict=True):
                out[band][city] = index(token)
    if any(set(values) != set(CITIES) for values in out.values()):
        raise ValueError(f"{m}: incomplete size coverage")
    return out
