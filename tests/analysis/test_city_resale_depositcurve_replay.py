"""Independent frozen-input replay for depositcurve."""

import csv
import json
import re
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
from html import unescape
from math import fsum, prod
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_chainproof_replay import LAST as PARENT
from tests.analysis.test_city_resale_chainproof_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-depositcurve-20261216-v1.json"
SHA = "576a2801e0645bd5ec18edb159176dbf4c4ae52da0860ef1d284588551e9a200"


FACTS = "docs/analysis/six-month/CITY_RESALE_DEPOSITCURVE_SOURCES_20261216.json"
EARLY = "docs/analysis/six-month/CITY_EARLY_CROSS_SOURCES_20261213.csv"


def source(doc):
    return json.loads(checked(FACTS, doc))


def checked(name, doc):
    raw = (ROOT.parents[1] / name).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][name]
    return raw


def verify_pages(root):
    data = source(load(LAST, SHA))

    def raw(meta):
        path = root / meta["url"].rsplit("/", 1)[1]
        stored = json.loads(path.with_suffix(".html.json").read_bytes())
        assert all(meta[k] == stored[k] for k in ("url", "sha256", "retrieved"))
        body = path.read_bytes()
        assert sha256(body).hexdigest() == meta["sha256"]
        return unescape(body.decode("utf-8"))

    pattern = r'(?s)<a\s+href="([^"]+)"[^>]*>人民币存款利率表([\d-]+)</a>\s*<span>\[\s*([\d-]+)\s*\]'
    first, last = [re.findall(pattern, raw(page)) for page in data["indexes"]]
    assert len(first) == 20 and last[0][1] == data["next_first"] == "2008-12-23"
    for r, (url, day, posted) in zip(data["records"], reversed(first), strict=True):
        assert r["url"] == "https://www.bankofchina.com/fimarkets/lilv/fd31/" + url[2:]
        linked = date.fromisoformat(re.search(r"/t(\d{8})_", url)[1])
        assert r["table_day"] == day and r["posted"] == posted
        assert r["public_by"] == max(day, posted, str(linked)) < r["retrieved"][:10]
        html = raw(r)
        assert f"<title>人民币存款利率表{day}</title>" in html
        table = re.findall(r"(?is)<table\b.*?</table>", html)
        assert len(table) == 1
        text = re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", table[0]))
        cells = text.split("1.整存整取")[1].split("2.零存整取")[0]
        values = re.findall(r"([一二三五]年)(\d+\.\d\d)", cells)
        assert [x for x, y in values] == ["一年", "二年", "三年", "五年"]
        assert [int(values[j][1].replace(".", "")) for j in (0, 2, 3)] == r["bp"]
    print("verified 2 index pages and 20 deposit sheets")


def extend(doc, dates, prices):
    for line in csv.DictReader(checked(EARLY, doc).decode().splitlines()):
        m = ix(line["month"])
        assert dates[m] == line["public_by_day"]
        prices[m].update({k: int(line[k]) for k in list(line)[5:]})


def changes(records, issue):
    cutoff = date.fromisoformat(issue) - timedelta(days=1)
    year, mon = divmod(ix(str(cutoff)) - 6, 12)
    start = date(year, mon + 1, min(monthrange(year, mon + 1)[1], cutoff.day))
    before, now = [
        next(r for r in reversed(records) if r["public_by"] <= str(d))
        for d in (start, cutoff)
    ]
    return {
        "from": before["public_by"],
        "to": now["public_by"],
        "changes": [now["bp"][i] - before["bp"][i] for i in range(3)],
    }


def accounting(z, active, labels, calls, keys):
    groups = defaultdict(list)
    for i, day in active.items():
        t, k = i
        if k not in keys:
            continue
        groups[day].append(i)
        groups["early" if t < "2019-10" else "late"].append(i)
    for key in ("early", "late", *z["events"]):
        ids = groups[key]
        q = z[key] if key in ("early", "late") else z["events"][key]
        assert q["n"] == len(ids) and q["months"] == len({t for t, k in ids})
        assert q["net"] == sum(sign(labels[i]) for i in ids)
        assert q["delta_sum_pp"] == pytest.approx(
            fsum(
                abs(labels[i] + calls[i] / 2) - abs(labels[i] - calls[i]) for i in ids
            ),
            abs=1e-9,
        )
    assert set(groups) - {"early", "late"} == set(z["events"])
    gains = [r["net"] for r in z["events"].values()]
    assert z["drop"] == sum(gains) - max([0, *gains])


def validate(g, z, records, prices, dates, lag):
    moves, labels, calendar, calls, active = {}, {}, {}, {}, {}
    missing = defaultdict(list)
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        c = calendar[t] = changes(records, w["issued_on"])
        one, three, five = c["changes"]
        flag = (
            ("P" if five < 0 and five < one else "")
            + ("B" if five < 0 else "")
            + ("C" if three < 0 and three < one else "")
            + "D"
        )
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            calls[t, k] = a = r["forecast_pct"]["A"]
            if not all(k in prices.get(i, {}) for i in range(m - 5, m + 1)):
                missing[t].append(k)
                continue
            earlier = prod(prices[j][k] + 0.5 for j in range(m - 5, m - 2))
            later = prod(prices[j][k] - 0.5 for j in range(m - 2, m + 1))
            if sign(a) == -1 and earlier < 10**9 and later > earlier:
                moves.setdefault(t, {})[k] = {"actions": flag, "deposit": c["to"]}
                if "P" in flag:
                    active[t, k] = c["to"]
    assert calendar == z["calendar"] and moves == z["rows"]
    assert {t: sorted(keys) for t, keys in missing.items()} == z["missing"]
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        accounting(q["episodes"], active, labels, calls, g["groups"][name])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_depositcurve():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    data = source(doc)["records"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        validate(base[s], doc["publication_proxy"][s], data, prices, dates, lag)


if __name__ == "__main__":
    import sys

    verify_pages(Path(sys.argv[1]))
