"""Second-publication clock and exact calendar permutations for a national signal."""

from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from datetime import date
from itertools import combinations
from urllib.parse import urlsplit

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_pmi import load
from .run_city_regime import _verified

SOURCE = ROOT / "docs/analysis/six-month/CITY_PMI_DATED_SOURCES_20261213.csv"
SOURCE_SHA = "2fcea30bbe0167dede3574eaf82caca0bfdfd12c404179594bdf444d5ec63ca1"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PMI_DATED_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9152e27ebb66c12d3ab4c067ed3287e8909e73640a740cc3ffb474fcc49d0ee0"
FIELDS = (
    "manufacturing_orders",
    "manufacturing_jobs",
    "services_orders",
    "services_jobs",
)
HOSTS = {"www.stats.gov.cn", "app.www.gov.cn", "drc.guizhou.gov.cn", "xxzx.fj.gov.cn"}


def corroborate(row: dict, ref: dict) -> date:
    url = urlsplit(row["source_url"])
    if url.scheme != "https" or url.netloc not in HOSTS or url.query or url.fragment:
        raise ValueError("unapproved survey copy")
    if url.netloc == "app.www.gov.cn":
        match = re.fullmatch(
            r"/govdata/gov/(\d{6})/(\d{2})/\d+/article\.html", url.path
        )
    else:
        match = re.fullmatch(r"/.*/t(\d{6})(\d{2})(?:_|%5F)\d+\.html?", url.path)
    if not match or date.fromisoformat(match[1] + match[2]) != date.fromisoformat(
        row["url_day"]
    ):
        raise ValueError("unmatched survey stamp")
    if any(
        row[k] != f"{ref['ticks'][i] / 10:.1f}"
        for k, i in zip(FIELDS, (0, 1, 4, 5), strict=True)
    ):
        raise ValueError("conflicting survey evidence")
    result = max(
        ref["public"],
        date.fromisoformat(row["report_day"]),
        date.fromisoformat(row["url_day"]),
    )
    if (
        result > date.fromisoformat(row["checked_on"])
        or row["observation_month"] != str(ref["month"])[:7]
    ):
        raise ValueError("invalid corroboration date")
    return result


def dated() -> dict:
    data = load()
    rows = list(csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()))
    first = date(2018, 1, 1)
    if len(rows) != 61 or len({r["source_url"] for r in rows}) != 61:
        raise ValueError("missing or duplicate copies")
    for j, r in enumerate(rows):
        ref = data[add_months(first, j)]
        ref["public"] = corroborate(r, ref)
        ref["strict"] = max(ref["public"], ref["strict"])
    return data


def distribution(
    flags: list[bool], points: list[tuple[int, int]], subsets: bool
) -> Counter:
    if len(points) != len(flags) or not flags:
        raise ValueError("unaligned permutations")
    n = len(flags)
    selections = (
        combinations(range(n), sum(flags))
        if subsets
        else ([(i + j) % n for i, v in enumerate(flags) if v] for j in range(n))
    )
    return Counter(
        (sum(points[i][0] for i in ids), sum(points[i][1] for i in ids))
        for ids in selections
    )


def exact(series: dict, group: str, subsets: bool = False) -> dict:
    batches = defaultdict(list)
    observed = [0, 0]
    for t in sorted(series):
        v = series[t]
        if v["active"]:
            for i, points in enumerate(v["points"]):
                observed[i] += points
        batches[t[:4] if group == "year" else t[5:7]].append(v)
    counts = Counter({(0, 0): 1})
    for rows in batches.values():
        sub = distribution(
            [v["active"] for v in rows], [v["points"] for v in rows], subsets
        )
        updated = Counter()
        for (x, y), n in counts.items():
            for (a, b), m in sub.items():
                updated[x + a, y + b] += n * m
        counts = updated
    total = sum(counts.values())
    if not counts[tuple(observed)]:
        raise ValueError("observed allocation missing")
    exceed = {
        "initial": sum(n for (i, j), n in counts.items() if i >= observed[0]),
        "revision": sum(n for (i, j), n in counts.items() if j >= observed[1]),
        "both": sum(
            n for (i, j), n in counts.items() if i >= observed[0] and j >= observed[1]
        ),
    }
    return {
        "observed": observed,
        "total": total,
        "at_least": exceed,
        "share": {k: n / total for k, n in exceed.items()},
    }


def permutations(traces: dict) -> dict:
    series = {}
    for t, r in traces["initial"].items():
        other = traces["revision"][t]
        if not (r["visible"] and other["visible"]):
            continue
        if r["active"] != other["active"]:
            raise ValueError("different votes on common clock")
        series[t] = {"active": r["active"], "points": [r["net"], other["net"]]}
    return {
        "months": len(series),
        "active": sum(r["active"] for r in series.values()),
        "within_year": exact(series, "year"),
        "within_month": exact(series, "month"),
        "month_subsets": exact(series, "month", True),
    }
