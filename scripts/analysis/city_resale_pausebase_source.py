"""Extract only the 68 permitted cities from the 2020–21 dual NBS releases."""

import json
import os
import re
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_fold_harness import REFERENCE, RESALE, run
from .run_city_regime import _verified

PARENT = "city-resale-flowedge-20261217-v1.json"
PARENT_SHA = "74d0308fb913b8227ce12921aca68535305ea55b07b3de58e413bf4dde0efd4f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PAUSEBASE_PROTOCOL_20261217.md"
PROTOCOL_SHA = "bec7776af642ae7b2e0676e5c25125a594254cfd022f7bc82f2e4e22237641e1"


def calendar(parent):
    def index(path):
        rows = json.loads(_verified(path, parent["inputs"][path.name]))["sources"]
        return {
            r["observation_month"]: r
            for r in rows
            if "2020-01" <= r["observation_month"] <= "2021-12"
        }

    a, b = index(RESALE), index(REFERENCE)
    if a.keys() != b.keys() or len(a) != 24:
        raise ValueError("incomplete two-year study")
    for m, r in sorted(a.items()):
        if any(r[k] != b[m][k] for k in ("market_pages", "public_by_day")):
            raise ValueError("mismatched publication")
        ticks = {**r["ticks"], **b[m]["ticks"]}
        if len(ticks) != 68 or ticks.keys() & HOLDOUT_CITIES:
            raise ValueError("unexpected study cities")
        yield m, r, ticks


def compact(element):
    return "".join(element.text_content().split())


def columns(tables, ticks, base, detail):
    values = {}
    width = 10 if detail else 8
    units = f"上月=100上年同月=100{base}年=100"
    for table in tables:
        text = compact(table)
        if units not in text or (detail and "90m2及以下90-144m2144m2以上" not in text):
            raise ValueError("unit or area header changed")
        for row in table.xpath(".//tr"):
            cells = row.xpath("./td|./th")
            if len(cells) != width:
                continue
            for i in [0] if detail else [0, 4]:
                key = compact(cells[i])
                if key not in ticks:
                    continue
                raw = [compact(x) for x in cells[i + 1 : i + (10 if detail else 4)]]
                if key in values or not all(
                    re.fullmatch(r"[1-9][0-9]*\.[0-9]", x)
                    or (detail and x == "--" and j % 3 == 0)
                    for j, x in enumerate(raw)
                ):
                    raise ValueError(f"duplicate or invalid prices: {key}")
                values[key] = [
                    None if x == "--" else int(x.replace(".", "")) for x in raw
                ]
    if values.keys() != ticks.keys():
        raise ValueError("missing price rows")
    return values


def parse(raw, m, base, ticks):
    from lxml import html

    dom = html.fromstring(raw.decode("utf8"))
    text = compact(dom)
    note = (
        "表示本月无成交记录"
        if m == "2020-01"
        else "如当月无成交，则视为价格总体水平无变动"
    )
    title = f"{m[:4]}年{int(m[-2:])}月70个大中城市"
    tables = dom.xpath("//table")
    if len(tables) != 12 or text.count(note) != 2:
        raise ValueError(f"review notes {m}")
    outputs = []
    for start in (0, 6):
        result = {}
        for i, label in enumerate(("新建商品住宅", "二手住宅")):
            for n, ending in ((1, "指数"), (3, "分类指数")):
                if text.count(f"表{n + i}：" + title + label + "销售价格" + ending) != (
                    2 if n == 1 else 4
                ):
                    raise ValueError(f"review table caption {m} {label} {ending}")
            whole = columns(tables[start + i : start + i + 1], ticks, base, False)
            bands = columns(
                tables[start + 2 + i * 2 : start + 4 + i * 2], ticks, base, True
            )
            if i and any(whole[k][: len(v)] != v for k, v in ticks.items()):
                raise ValueError(f"mismatched resale data {m}")
            for k, v in whole.items():
                missing = [j for j, x in enumerate(bands[k]) if x is None]
                if missing != ([6] if (m, i, k) == ("2020-01", 1, "锦州") else []):
                    raise ValueError(f"review missing price {m} {k}")
                fields = result.setdefault(k, {})
                fields["resale" if i else "new"] = [v[0], *bands[k][::3]]
                if i:
                    fields["fixed"] = [v[2], *bands[k][2::3]]
        outputs.append(result)
    if outputs[0] != outputs[1]:
        raise ValueError("two layouts disagree")
    return outputs[0]


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    cache = Path(os.environ["CROW_PAUSE_CACHE"])
    series = {}
    for m, r, ticks in calendar(parent):
        ((digest, url),) = r["market_pages"].items()
        meta = json.loads((cache / (m + ".json")).read_bytes())
        stamp = datetime.fromisoformat(meta["taken_at"])
        if (
            stamp.utcoffset() != timedelta(hours=8)
            or str(stamp.date()) < r["public_by_day"]
            or meta["url"] != url
            or meta["sha256"] != digest
        ):
            raise ValueError("source metadata drift")
        raw = _verified(cache / (m + ".html"), digest)
        series[m] = {
            **meta,
            "day": r["public_by_day"],
            "base": r["base"],
            "cities": parse(raw, m, r["base"], ticks),
        }
    return {
        "series": series,
        "protocol_sha256": PROTOCOL_SHA,
        "extractor_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    run(build)
