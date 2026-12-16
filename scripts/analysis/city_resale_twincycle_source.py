"""Read the same early bulletins, requiring the commercial (not all-new) table."""

import argparse
import csv
import io
import json
import re
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_early_cross_source import KEYS, manifest, tick
from .city_path_history import GB, SOURCES, extract
from .city_resale_flatbase_source import CITIES, EARLY_SHA, NAMES, ORIGINAL
from .run_city_regime import _verified

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINCYCLE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "845bab69b4f3e5df6610b5c78dd74ddb102b006a04a667d78a8e468931c0c770"
MODULE = "scripts/analysis/city_resale_twincycle_source.py"


def table(rows, en, commercial):
    title = "新建商品住宅价格指数" if commercial else "二手住宅价格指数"
    if en:
        title = (
            "PriceIndicesof"
            + ("NewlyConstructedCommercial" if commercial else "Second-Hand")
            + "ResidentialBuildings"
        )
    head = ["Cities" if en else "城市", title] * 2
    if head not in rows:
        return None
    pos = rows.index(head)
    if (
        rows[pos + 1]
        != (["M/M", "Y/Y", "FixedBase"] if en else ["环比", "同比", "定基"]) * 2
    ):
        raise ValueError("unexpected comparison columns")
    out = {}
    for row in rows[pos + 2 :]:
        if en and row == [""] * 8:
            continue
        if commercial and len(row) == 1 and row[0].startswith(("*", "＊", "Notes:*")):
            continue
        if len(row) != 8:
            raise ValueError(("malformed city pair", row[:1]))
        for j in (0, 4):
            name = row[j]
            if commercial and name in ("Beijing*", "北京＊", "北京*"):
                name = name[:-1]
            k = NAMES.get(name) if en else name
            if k not in CITIES:
                continue
            if k in out:
                raise ValueError("duplicate price")
            out[k] = [tick(row[j + 1]), tick(row[j + 2])]
    if out.keys() != set(CITIES):
        raise ValueError(("incomplete early panel", set(CITIES) - out.keys()))
    return out


def parse(m, i, raw):
    if m == "2011-08" and not i:
        raw = raw.replace(b"\xef\xbb\xbf<!-- /8962/", b"<!-- /8962/")
    html = raw.decode("gb18030" if SOURCES[m][i].split("/")[2] in GB else "utf-8-sig")
    if m == "2012-02" and i == 1:
        html = html[: html.rindex("</tr>") + 5] + "</table>"
    en = m in ("2011-11", "2012-01")
    pairs: dict[str, dict] = {}
    for part in re.findall(r"(?is)<table\b(?:(?!<table\b).)*?</table>", html):
        page = Tables()
        page.feed(part)
        for _, rows in page.tables:
            for tag in ("new", "resale"):
                x = table(rows, en, tag == "new")
                if x is not None and pairs.setdefault(tag, x) != x:
                    raise ValueError("conflicting duplicate tables")
    if "resale" not in pairs:
        raise ValueError("missing resale table")
    return pairs


def merge(pages, anchor):
    if len(pages) not in (1, 2):
        raise ValueError("invalid number of originals")
    out = {}
    for tag in ("new", "resale"):
        versions = [p[tag] for p in pages if tag in p]
        if len(versions) != len(pages):
            if tag == "new":
                continue
            raise ValueError("missing anchor")
        if versions[0] != versions[-1]:
            raise ValueError("conflicting reprints")
        out[tag] = versions[0]
    if {k: v[0] for k, v in out["resale"].items()} != anchor:
        raise ValueError("changed resale anchor")
    return out


def build(folder):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    early = csv.DictReader(io.StringIO(_verified(ORIGINAL, EARLY_SHA).decode("utf8")))
    data = {}
    for s, row in zip(manifest(), early, strict=True):
        m = s["observation_month"]
        if (
            m != row["month"]
            or s["public_by_day"] != row["public_by_day"]
            or s["input_available_at"] != row["input_available_at"]
        ):
            raise ValueError("changed source clock")
        pages = []
        for i, e in enumerate(s["evidence"], 1):
            raw = _verified(folder / f"{m}-{i}.html", e["sha256"])
            meta = {
                "source_url": e["url"],
                "final": e["resolved_url"],
                "retrieved_at": e["retrieved_at"],
            }
            pages.append((meta, raw))
        if extract(m, pages) != s:
            raise ValueError("original verification failed")
        anchor = {k: int(row[k]) for k in KEYS} | {
            k: round(x * 10) for k, x in s["city_indices"].items()
        }
        ticks = merge([parse(m, i, raw) for i, (_, raw) in enumerate(pages)], anchor)
        data[m] = {
            k: s[k] for k in ("public_by_day", "input_available_at", "evidence")
        } | {"ticks": ticks}
    return {
        "protocol_sha256": PROTOCOL_SHA,
        "source_sha256": sha256((ROOT / MODULE).read_bytes()).hexdigest(),
        "sources": data,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--copies", type=Path, required=True)
    cli.add_argument("--output", required=True)
    args = cli.parse_args()
    path = safe_output(args.output)
    raw = (
        json.dumps(build(args.copies), ensure_ascii=False, allow_nan=False, indent=2)
        + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(raw)
    print(path, sha256(raw).hexdigest())
