"""Recover only matched inventory rows from the pinned weekly editions."""

import argparse
import io
import json
import re
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_weekly_turnover import LINK, ZONE
from .run_city_regime import _verified
from .run_city_resale_turnspan_source import reports

PARENT = "city-resale-lonewave-20261215-v1.json"
PARENT_SHA = "a464e452ae62f7ff35e1c54c46a497c268d7b7212611d8dce7acb6b3fbcb6e2e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STOCKYEAR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "121ab33b871071a7fcf07e5e8a5e468a50673b52c59c89637119a2dc6ce4282d"
BOC = "重点城市库存去化水平"
GJ = "重点城市商品房库存及去化周期"
EARLY = "城市可售面积(万平米)环比(%)3个月移动日均成交量(平米)环比(%)存量去化月数(3个月移动平均)环比(个月)"
LATE = (
    "城市可售面积(万方)同比去年同期3个月移动日均成交面积(万方)去化周期(月)同期增减(月)"
)
NAMES = [
    "北京",
    "深圳",
    "广州",
    "南京",
    "杭州",
    "福州",
    "厦门",
    "宁波",
    "南宁",
    "温州",
    "泉州",
    "青岛",
    "南昌",
    "惠州",
    "合肥",
]
INTEGER = r"(?:\d{1,3}(?:,\d{3})+|\d+)"
RATE = r"(?:NA|\(\d+\.\d\)|\d+\.\d)"
FORMAT = {
    BOC: re.compile(rf"({INTEGER}) {RATE} ({INTEGER}) {RATE} (\d+\.\d) {RATE}"),
    GJ: re.compile(rf"({INTEGER}) -?\d+% (\d+\.\d) (\d+\.\d) (?:-?\d+\.\d+|-)"),
}


def parse(pages, title, vendor):
    text = " ".join(unicodedata.normalize("NFKC", " ".join(pages)).split())
    if text.count(title) != 1:
        raise ValueError("wrong inventory title")
    body, sep, credit = text.split(title)[1].partition("来源:")
    header = EARLY if title == BOC else LATE
    provider = (
        ("万得数据及中银证券", "万得,中银国际证券", "万得,中银证券")
        if title == BOC
        else (vendor + ",国金证券研究所",)
    )
    if not sep or not body.replace(" ", "").startswith(header):
        raise ValueError("missing inventory columns")
    if not credit.replace(" ", "").lower().startswith(provider):
        raise ValueError("inventory vendor mismatch")
    values: dict[str, list[int] | None] = {}
    for k in NAMES:
        if k not in body:
            continue
        if body.count(k) != 1:
            raise ValueError("duplicate inventory city")
        row = body.split(k)[1].strip()
        match = FORMAT[title].match(row)
        if not match or (row[match.end() :] and not row[match.end()].isspace()):
            values[k] = None
            continue
        stock, flow, months = (
            int(x.replace(",", "").replace(".", "")) for x in match.groups()
        )
        values[k] = [stock, flow, months] if min(stock, flow, months) > 0 else None
    return values


def extract(job):
    import pymupdf
    import pypdf

    path, title, info = job
    data = _verified(path, info["sha256"])
    start = info["anchor"] - 1
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        pages = [pdf[i].get_text() for i in range(start, min(len(pdf), start + 4))]
    (begin,) = [i for i, s in enumerate(pages) if title in s]
    end = next(
        i for i in range(begin, len(pages)) if "来源" in pages[i].split(title)[-1]
    )
    p = pypdf.PdfReader(io.BytesIO(data))
    other = [p.pages[i].extract_text() for i in range(start + begin, start + end + 1)]
    try:
        a = parse(pages[begin : end + 1], title, info["vendor"])
        b = parse(other, title, info["vendor"])
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc
    keep = {k: v for k, v in a.items() if v and v == b.get(k)}
    if not keep:
        raise ValueError(f"{path.name}: no verified inventory")
    skipped = {
        k: "unusable" if a.get(k) == b.get(k) else "reader_difference"
        for k in sorted((a.keys() | b.keys()) - keep.keys())
    }
    return {**info, "page": start + begin + 1, "cities": keep, "skipped": skipped}


def editions(doc):
    for key in ("PULSE", "CLOSE"):
        f = f"docs/analysis/six-month/CITY_RESALE_{key}_SOURCES_20261214.json"
        for r in json.loads(_verified(ROOT / f, doc["sources"][f]))["reports"]:
            if r["status"] != "candidate":
                continue
            stamp = max(
                r[k]
                for k in ("visible", "issued", "created", "modified", "date", "linked")
            )
            yield (
                key,
                BOC,
                {
                    "code": r["id"],
                    "listed": r["date"],
                    "cover": r["issued"],
                    "ready": stamp,
                    "retrieved": r["pdf"][0],
                    "anchor": r["page"],
                    "sha256": r["pdf"][1],
                    "vendor": "wind",
                    "source": "BOC",
                },
            )
    for r in reports():
        link = LINK.fullmatch(r["url"])
        if not link:
            raise ValueError("unexpected weekly report link")
        linked = datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date()
        yield (
            "CHAIN",
            GJ,
            {
                "code": link[1],
                "listed": str(r["listed"]),
                "cover": r["cover"],
                "ready": max(str(linked), str(r["listed"]), r["cover"], r["file_day"]),
                "retrieved": r["verified_at"],
                "anchor": int(r["table_page"]),
                "sha256": r["sha256"],
                "vendor": r["vendor"],
                "source": "GJ",
                "end": str(r["end"]),
            },
        )


def jobs(doc, roots):
    for key, title, info in editions(doc):
        code = info["code"]
        filename = f"H3_{code}_1.pdf" if key == "CHAIN" else code + ".pdf"
        path = (roots[key] / filename).resolve()
        if path.parent != roots[key].resolve():
            raise ValueError("invalid capture path")
        yield path, title, info


def build(roots):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    with ProcessPoolExecutor(max_workers=4) as pool:
        selected = list(pool.map(extract, jobs(doc, roots)))
    return {
        "kind": "city_resale_stockyear_source_v1",
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "protocol_sha256": PROTOCOL_SHA,
        "input_available_at": datetime.now(ZONE).isoformat(),
        "historical_vintage_verified": False,
        "fields": [
            "stock_10000_sqm",
            "printed_flow_BOC_sqm_GJ_1000_sqm",
            "months_tenths",
        ],
        "editions": selected,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("pulse", "close", "chain"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    result = build({k.upper(): getattr(args, k) for k in ("pulse", "close", "chain")})
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as handle:
        handle.write(raw)
    print(path, sha256(raw).hexdigest())
