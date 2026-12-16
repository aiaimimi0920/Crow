"""Poly Development acquisitions: separate location, usage and acquisition route."""

import re
from collections import Counter

from .city_resale_landentry_source import catalog, cities, document, write

SHEET = "docs/analysis/six-month/CITY_RESALE_LANDPOLY_SOURCES_20261216.json"
PUBLIC = {
    "挂牌",
    "拍卖",
    "招标",
    "招拍挂",
    "投标",
    "拍卖和挂牌",
    "招挂复合",
    "招标挂牌复合式出让",
}
OTHER = {"合作", "股权收购", "收购", "产交所挂牌"}


def table(text):
    count = re.search(r"增加房地产项目(\d+)个", text)
    rows = text.split("权益比例", 1)[1].split("%")[:-1]
    if not count or len(rows) != int(count[1]):
        raise ValueError("project count mismatch")
    parsed = []
    for i, r in enumerate(rows, 1):
        a = r.split("权益比例")[-1]
        m = re.search(
            r"(?:联合)?(招拍挂|挂牌|拍卖|合作|招标|收购)([一-龥、，/（）]+)[0-9]", a
        )
        if not m or not a.startswith(str(i)):
            raise ValueError(("missing use or out of order", i, a[:35]))
        parsed.append((a[len(str(i)) : m.start()], m[1], m[2]))
    return parsed


def prose(text):
    pattern = r"通过([^。]{1,14}?)方式(?:联合)?(?:取得|获取)"
    parts = re.split(pattern, text)
    if len(parts) < 3 or len(parts) // 2 != text.count("见图"):
        raise ValueError("incomplete project text")
    parsed = []
    for route, r in zip(parts[1::2], parts[2::2], strict=True):
        if route not in PUBLIC | OTHER:
            raise ValueError("unrecognized route")
        uses = re.findall(r"土地用途均?为?([^。；，,]+)", r)
        parsed.append((r.split("见图", 1)[0], route, "、".join(uses)))
    return parsed


def profile(records, names):
    count = Counter()
    for location, route, use in records:
        city = next((k for k in names if location.startswith(k)), None)
        residential = bool(re.search("住宅|商住|居住", use))
        count["all"] += 1
        count["unknown"] += int(not use)
        if city:
            count["cities", city] += 1
            if residential and route in PUBLIC:
                count["open", city] += 1
    return {
        "projects": count["all"],
        "unknown_use": count["unknown"],
        **{
            name: {k: count[name, k] for k in names if count[name, k]}
            for name in ("cities", "open")
        },
    }


def extract(root):
    pages, items = catalog(root, "poly", "600048", "9900000161", 171)
    reports = {}
    keys = cities()
    for d, ref, title in items:
        if "获得房地产项目的公告" not in title:
            continue
        meta, text = document(root, d, ref, "600048")
        if (
            "保利" not in text[:140]
            or "获得房地产项目" not in text[:180]
            or "特此公告" not in text
        ):
            raise ValueError(("wrong document", ref))
        main = text.split("特此公告", 1)[0]
        layout = "table" if "序号" in main else "prose"
        records = table(main) if layout == "table" else prose(main)
        reports[d] = {
            **meta,
            "title": title,
            "layout": layout,
            **profile(records, keys),
        }
    if len(reports) != 167 or len({d[:7] for d in reports}) != len(reports):
        raise ValueError("unverified Poly calendar")
    return {
        "poly": {
            "stock": "600048,9900000161",
            "searchkey": "项目",
            "pages": pages,
            "reports": reports,
        }
    }


if __name__ == "__main__":
    write(SHEET, extract)
