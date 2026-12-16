"""Extract Wuhan size shares by label and test the integer-count interpretation."""

import json
import re
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT

from .city_resale_landentry_source import write
from .city_wuhan_supply_source import extract as verify_brief
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_wuhan_supply import BRIEFS, BRIEFS_SHA

SHEET = "docs/analysis/six-month/CITY_RESALE_WHMIX_SOURCES_20261216.json"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WHMIX_PROTOCOL_20261216.md"
PROTOCOL_SHA = "23cf8380b9a1cfc2b538dd41caee43201ae26b4bcd13a30f76233e104e5776e5"
SHARE = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d{1,2})?)%")
UNITS = re.compile(
    r"新建(?:商品)?住房(?:网签)?销售面积为?[\d.]+万㎡[、（]([\d.]+万?)套"
)


def shares(text):
    section = text.split("90㎡－120㎡（含120㎡）")
    if len(section) != 2:
        raise ValueError("ambiguous size section")
    items = section[1].split("。")[0].split("；")
    edge = 144 if "144㎡" in section[1] else 140
    labels = [
        "90㎡以下（含90㎡）",
        "的新建住房",
        f"120㎡－{edge}㎡（含{edge}㎡）",
        f"{edge}㎡以上",
    ]
    values = []
    if len(items) != 4:
        raise ValueError("incomplete shares")
    for label in labels:
        cells = [v for v in items if v.startswith((label, "户型" + label))]
        if (
            len(cells) != 1
            or "占比" not in cells[0]
            or len(SHARE.findall(cells[0])) != 1
        ):
            raise ValueError("missing or duplicate size")
        m = SHARE.search(cells[0])
        if m.end() != len(cells[0]):
            raise ValueError("unexpected share text")
        values.append(m[1])
    return edge, values


def bounds(values):
    out = []
    for s in values:
        v = Decimal(s)
        step = 10 ** (2 + v.as_tuple().exponent)
        center = int(v * 200)
        out.append((center - step, center + step))
    return out


def compatible(values, total):
    spans = bounds(values)
    if total is None:
        return sum(a for a, b in spans) <= 20000 <= sum(b for a, b in spans)
    ranges = [((a * total + 19999) // 20000, b * total // 20000) for a, b in spans]
    return all(a <= b for a, b in ranges) and sum(a for a, b in ranges) <= total <= sum(
        b for a, b in ranges
    )


def parse(text):
    text = re.sub(r"\s+", "", text).replace("％", "%").replace("平方米", "㎡")
    edge, values = shares(text)
    found = UNITS.findall(text)
    if len(found) > 1:
        raise ValueError("duplicate unit total")
    printed = found[0] if found else None
    units = int(printed) if printed and not printed.endswith("万") else None
    if units is not None and units <= 0:
        raise ValueError("invalid units")
    return {
        "edge": edge,
        "shares": values,
        "printed": printed,
        "units": units,
        "sum_ok": compatible(values, None),
        "units_ok": compatible(values, units) if units else None,
    }


def checked(root, url, digest):
    p = root / url.split("/")[-1]
    meta = json.loads(p.with_suffix(".meta.json").read_bytes())
    raw = p.read_bytes()
    stamp = datetime.fromisoformat(meta["retrieved"])
    if (
        meta["url"] != url
        or meta["sha256"] != digest
        or sha256(raw).hexdigest() != digest
        or stamp.utcoffset() != datetime.now(BEIJING).utcoffset()
        or stamp > datetime.now(BEIJING)
    ):
        raise ValueError("different source snapshot")
    return raw, meta


def extract(root):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(BRIEFS, BRIEFS_SHA))
    pages = [checked(root, u, h)[1] for u, h in old["directory_sha256"].items()]
    reports = {}
    for r in old["sources"]:
        u = r["source_url"]
        raw, meta = checked(root, u, r["snapshot_sha256"])
        m = r["observation_month"]
        check = verify_brief(raw, m, r["published_at"][:10])
        if any(r[k] != v for k, v in check.items()):
            raise ValueError("brief changed")
        by = max(
            r["published_at"][:10],
            str(date.fromisoformat(re.search(r"/t(\d{8})_", u)[1])),
        )
        if by >= meta["retrieved"][:10] or m in reports:
            raise ValueError("invalid source time")
        body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").select_one(
            ".article-box"
        )
        reports[m] = {
            **meta,
            "published": r["published_at"],
            "by": by,
            "scope": r["sales"]["name"],
            **parse(body.get_text()),
        }
    return {"pages": pages, "reports": reports}


if __name__ == "__main__":
    write(SHEET, extract)
