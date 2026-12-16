"""Freeze 2010 filing evidence and unadjusted daily quotes. No outcome data."""

import json
from datetime import date
from hashlib import sha256
from io import BytesIO

from .city_resale_citybank_source import FACTS as BANKS
from .city_resale_citybank_source import HOST, price
from .city_resale_localbond_source import LAST, read

FACTS = "docs/analysis/six-month/CITY_RESALE_DEVQUOTE_SOURCES_20261216.json"
CALENDAR_SHA = "95c6a5d905554d18e8241de9bb66f85a6add438360a0cedb35dbe536171f7687"
STATIC = "https://static.cninfo.com.cn/finalpage/"
# Candidate, dated address evidence, operating evidence, filing id.
DOCUMENTS = {
    "600376": (
        "北京",
        "办公地址北京市西城区复兴门",
        "销售签约面积91万平米",
        "2011-03-17/59131435",
    ),
    "600266": (
        "北京",
        "办公地址北京市海淀区大柳树",
        "公司的房地产业务目前主要分布于北京",
        "2011-03-25/59170926",
    ),
    "600133": (
        "武汉",
        "办公地址武汉市东湖开发区",
        "主营业务为科技园区开发与销售",
        "2011-03-18/59138221",
    ),
    "600322": (
        "天津",
        "办公地址天津市和平区",
        "公司实现商品房合同销售面积",
        "2011-03-30/59199247",
    ),
    "600665": (
        "西安",
        "办公地址西安高新技术开发区",
        "主要来源于住宅开发项目的销售",
        "2011-03-24/59165544",
    ),
    "600048": (
        "广州",
        "办公地址广州市海珠区",
        "实现销售签约面积688.39万平方米",
        "2011-03-01/59059774",
    ),
    "000006": (
        "深圳",
        "办公地址深圳市罗湖区",
        "公司房地产开发与销售工作进展顺利",
        "2011-03-31/59206389",
    ),
    "000011": (
        "深圳",
        "办公地址中国深圳市人民南路",
        "本公司以房地产开发为主业",
        "2011-04-26/59336144",
    ),
    "600533": (
        "南京",
        "办公地址南京市龙蟠路",
        "南京上城风景一期北片南京市栖霞区",
        "2011-04-12/59253976",
    ),
    "600064": (
        "南京",
        "办公地址南京经济技术开发区",
        "房地产业务完成合同销售面积",
        "2011-03-29/59190718",
    ),
    "000517": (
        "宁波",
        "办公地址浙江省宁波市海曙区",
        "造全国一流的房地产开发企业",
        "2011-04-19/59289160",
    ),
    "000631": (
        "杭州",
        "办公地址长春市朝阳区",
        "分产品情况房地产开发",
        "2011-03-26/59178085",
    ),
}


def evidence(root, name, location, terms):
    from pypdf import PdfReader

    raw, meta = read(
        root, name + ".pdf", name + ".pdf.meta", STATIC + location + ".PDF"
    )
    pages = [
        "".join(p.extract_text().split()) for p in PdfReader(BytesIO(raw)).pages[:24]
    ]
    matches = {}
    for phrase in terms:
        found = [j for j, text in enumerate(pages, 1) if phrase in text]
        if not found:
            raise ValueError(f"{name}: missing evidence {phrase}")
        matches[phrase] = found[0]
    return {**meta, "matches": matches}


def bars(data, symbol, freq, start, end):
    info = data["data"][symbol]
    if data["code"] != 0 or info["qt"][symbol][2] != symbol[2:]:
        raise ValueError("different quoted security")
    rows = info[freq]
    out = {}
    for r in rows:
        day = date.fromisoformat(r[0]).isoformat()
        o, c, h, l = map(price, r[1:5])
        if (
            not start <= day <= end
            or day in out
            or not l <= min(o, c) <= max(o, c) <= h
        ):
            raise ValueError("invalid session")
        out[day] = [o, c]
    if not 0 < len(out) < 640 or sorted(out) != list(out):
        raise ValueError("invalid quotes")
    return out


def reconcile(days, months):
    start = {}
    finish = {}
    for d, (o, c) in sorted(days.items()):
        start.setdefault(d[:7], o)
        finish[d[:7]] = (d, c)
    if {d: [start[m], c] for m, (d, c) in finish.items()} != months:
        raise ValueError("monthly check failed")


def series(root, code, calendar):
    symbol = ("sh" if code.startswith("6") else "sz") + code
    records = {}

    def fetch(tag, freq, start, end):
        file = code + "-" + tag + ".json"
        url = f"{HOST}{symbol},{freq},{start},{end},640,"
        raw, records[tag] = read(root, file, file + ".meta", url)
        return bars(json.loads(raw), symbol, freq, start, end)

    days = {}
    for y in range(2011, 2026, 2):
        days.update(
            fetch(str(y), "day", str(y) + "-01-01", min(str(y + 1) + "-12-31", LAST))
        )
    if not days.keys() <= calendar or max(days) != LAST:
        raise ValueError("different trading calendar")
    monthly = fetch("month", "month", "2011-01-01", LAST)
    checked = days.copy()
    extra = None
    if code == "600322":
        # The provider has no monthly bar in the suspension month. Do not
        # condition earlier daily availability on a later suspension notice.
        extra = evidence(
            root,
            "600322-resume",
            "2025-01-01/1222192857",
            ("600322", "2024年12月18日开市起停牌", "2025/1/2"),
        )
        short = fetch("dec", "day", "2024-12-01", "2024-12-31")
        expected = {d for d in calendar if "2024-12-01" <= d < "2024-12-18"}
        actual = {d: o for d, o in days.items() if d.startswith("2024-12")}
        if actual.keys() != expected or actual != short or "2025-01-02" not in days:
            raise ValueError("different suspension period")
        checked = {d: v for d, v in days.items() if d not in expected}
    reconcile(checked, monthly)
    return {"cents": days, "raw": records, "months": len(monthly), "suspension": extra}


def prepare(root, bank_bytes):
    if sha256(bank_bytes).hexdigest() != CALENDAR_SHA:
        raise ValueError("unverified calendar")
    sessions = set(json.loads(bank_bytes)["days"])
    results = {}
    for code, (city, address, activity, location) in DOCUMENTS.items():
        if date.fromisoformat(location[:10]) >= date(2011, 6, 1):
            raise ValueError("late disclosure")
        proof = evidence(root, code, location, (code, "2010年", address, activity))
        entry = results[code] = {
            "candidate": city,
            "filing": proof,
            "eligible": city in address,
        }
        if entry["eligible"]:
            entry.update(series(root, code, sessions))
    return {"calendar_sha": CALENDAR_SHA, "companies": results}


if __name__ == "__main__":
    import sys
    from pathlib import Path

    from src.analysis.six_month.__main__ import ROOT

    data = prepare(Path(sys.argv[1]), (ROOT / BANKS).read_bytes())
    payload = (
        json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode()
    with (ROOT / FACTS).open("xb") as f:
        f.write(payload)
    print(sha256(payload).hexdigest())
