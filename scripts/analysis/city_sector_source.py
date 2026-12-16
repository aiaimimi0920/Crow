"""Classify explicit real-estate contraction mentions, never infer expansion by omission."""

import argparse
import csv
import io
import json
import re
from calendar import month_name
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

from . import city_pmi, city_pmi_dated
from .run_city_regime import _verified

FIELDS = ("period", "edition", "status", "retrieved", "sha256")
CN = re.compile("房地产[^，。；]{0,65}(临界点以下|低于临界点|收缩区间)")
EN = re.compile(
    "realestate[^.;]{0,150}(belowthethreshold|lowerthanthethreshold|contraction(range|interval|zone))"
)


def catalog():
    def read(module):
        return list(
            csv.DictReader(
                _verified(module.SOURCE, module.SOURCE_SHA).decode().splitlines()
            )
        )

    originals = city_pmi.load()
    confirmed = city_pmi_dated.dated()
    copies = {r["observation_month"]: r for r in read(city_pmi_dated)}
    for row in read(city_pmi):
        m = row["observation_month"]
        ref = city_pmi.parse(row)["month"]
        yield m, originals[ref], confirmed[ref], row, copies.get(m)


def classify(paragraphs, english):
    if english:
        if not any(
            "businessactivity" in x and ("industry" in x or "industries" in x)
            for x in paragraphs
        ):
            raise ValueError("missing English activity section")
        keyword, pattern = "realestate", EN
    else:
        if not any(re.search(r"服务业商务活动指数为\d\d\.\d%", x) for x in paragraphs):
            raise ValueError("missing Chinese activity section")
        keyword, pattern = "房地产", CN
    mentions = {p for p in paragraphs if keyword in p}
    if not mentions:
        return "unlisted"
    if len(mentions) != 1:
        raise ValueError("ambiguous sector mentions")
    text = mentions.pop()
    if (
        text.count(keyword) != 1
        or not pattern.search(text)
        or re.search(r"未低于|不低于|notbelow|notlower", text.split(keyword)[-1])
    ):
        raise ValueError("unclassified sector language")
    return "below"


def inspect(path, row):
    from lxml import html

    data = path.read_bytes()
    meta = json.loads(path.with_suffix(".json").read_bytes())
    url = row["source_url"]
    if meta["url"] != url or sha256(data).hexdigest() != meta["sha256"]:
        raise ValueError("different release bytes")
    dom = html.fromstring(data.decode("utf-8-sig"))
    full = "".join(dom.text_content().lower().split())
    ps = ["".join(p.text_content().lower().split()) for p in dom.xpath("//p")]
    day = row.get("report_day") or row["public_by_day"]
    y, m, d = day.split("-")
    if not any(v in full for v in (day, day.replace("-", "/"), f"{y}年{m}月{d}日")):
        raise ValueError("different release date")
    english = "/english/" in url
    year, period = row["observation_month"].split("-")
    if english:
        if month_name[int(period)].lower() not in full[:150] or year not in full[:150]:
            raise ValueError("wrong English report month")
    elif f"{year}年{int(period)}月中国采购经理指数运行情况" not in full:
        raise ValueError("wrong Chinese report month")
    keyword = "realestate" if english else "房地产"
    if full.count(keyword) != sum(p.count(keyword) for p in ps):
        raise ValueError("unparsed mention")
    return classify(ps, english), meta["taken_at"], meta["sha256"]


def snapshot(cache):
    rows = []
    for m, _, _, row, alt in catalog():
        name = Path(row["source_url"]).name
        primary = cache / (m + ".html" if name == "index.shtml" else name)
        rows.append((m, "original", *inspect(primary, row)))
        if alt:
            path = cache / ("copy-" + m + ".html")
            rows.append((m, "copy", *inspect(path, alt)))
    return rows


def load(raw):
    source = csv.DictReader(raw.decode().splitlines(), strict=True)
    if source.fieldnames != list(FIELDS):
        raise ValueError("unexpected sector schema")
    rows = {}
    for r in source:
        if None in r or None in r.values():
            raise ValueError("malformed row")
        j = r["period"], r["edition"]
        seen = datetime.fromisoformat(r["retrieved"])
        if (
            j in rows
            or r["status"] not in ("below", "unlisted")
            or not re.fullmatch("[0-9a-f]{64}", r["sha256"])
            or seen.utcoffset() != timedelta(hours=8)
        ):
            raise ValueError("invalid sector record")
        rows[j] = (r["status"], seen.date())
    result = {}
    for m, v, paired, _, alt in catalog():
        if (m, "original") not in rows:
            raise ValueError("missing primary release")
        state, taken = rows.pop((m, "original"))
        if taken < v["strict"]:
            raise ValueError("impossible release clock")
        other = rows.pop((m, "copy"), None)
        if (
            bool(alt) != bool(other)
            or other
            and (other[0] != state or other[1] < paired["public"])
        ):
            raise ValueError("mismatched second release")
        result[m] = {
            "below": state == "below",
            "orders": v["ticks"][4],
            "published": str(v["public"]),
            "strict": str(v["strict"]),
            "paired": str(paired["public"]),
            "retrieved": str(max(taken, other[1]) if other else taken),
        }
    if rows:
        raise ValueError("foreign report")
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(snapshot(args.cache))
    raw = buf.getvalue().encode("utf8")
    load(raw)
    with args.output.open("xb") as f:
        f.write(raw)


if __name__ == "__main__":
    main()
