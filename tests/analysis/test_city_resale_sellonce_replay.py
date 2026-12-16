"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load
from tests.analysis.test_city_resale_selltape_replay import LAST as PARENT
from tests.analysis.test_city_resale_selltape_replay import SHA as PARENT_SHA

LAST = "city-resale-sellonce-20261216-v1.json"
SHA = "1d3a488615267a8f07f74488c1ebd9b0b6882cf5530e5e75051b5a7da857976c"

import csv
from datetime import date, timedelta
from hashlib import sha256

from tests.analysis.test_city_resale_selltape_replay import check, rebuild

CAL = "docs/analysis/six-month/CITY_BEIJING_OWNER_QUOTE_SOURCES_20261213.csv"


def weekly(doc, dates):
    data = (ROOT.parents[1] / CAL).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][CAL]
    rows = {
        date.fromisoformat(r["end"]): r
        for r in csv.DictReader(data.decode().splitlines())
    }
    pairs = {}
    for t in dates:
        if not "2020-01-12" <= t <= "2022-07-12":
            continue
        choices = [
            d
            for d, r in rows.items()
            if 2 <= (date.fromisoformat(t) - d).days <= 28 and r["listed"] < t
        ]
        if not choices:
            continue
        last = max(choices)
        first = last - timedelta(days=28)
        if first not in rows:
            continue
        a, b = rows[first], rows[last]
        assert a["cover"] and b["cover"]
        if max(x[k] for x in (a, b) for k in ("listed", "cover")) >= t:
            continue
        delta = int(b["quote_bp"]) - int(a["quote_bp"])
        n = int(b["units"]) - int(a["units"])
        pairs[t] = int(delta >= 2 and n > 0) - int(delta <= -2 and n < 0)
    assert len(pairs) == 18
    return pairs


def reconstruct(dates, news, pairs):
    fired = {}
    results = {}
    for t in dates:
        for k in ("北京", "深圳", "广州"):
            row = news.get(t, {}).get("rows", {}).get(k)
            x = row["signals"][0] if row else 0
            y = pairs.get(t, 0) if k == "北京" else 0
            if not (x or y):
                continue
            b = int(x + y > 0) - int(x + y < 0)
            sides = [b, b, x, y]
            for i in [0, 2, 3]:
                if not sides[i]:
                    continue
                if any(ix(t) - j < 6 for j in fired.get((k, i), [])):
                    sides[i] = 0
                else:
                    fired.setdefault((k, i), []).append(ix(t))
            results.setdefault(t, {"rows": {}})["rows"][k] = {
                "news": x,
                "weekly": y,
                "signals": sides,
            }
    return results


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_first_notification():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    dates = [w["origin"] for w in panel["initial"]["windows"]]
    pairs = weekly(doc, dates)
    news = rebuild(doc, dates)
    expected = reconstruct(dates, news, pairs)
    assert expected == doc["signals"]
    for stage, g in panel.items():
        changes = []
        for w in g["windows"]:
            t = w["origin"]
            c = w["cities"]["北京"]
            if c["forecast_pct"]["A"] * pairs.get(t, 0) < 0:
                changes.append([t, pairs[t] * c["observed_sign"]])
        assert changes == doc["publication_proxy"][stage]["raw_weekly_changes"]
    check(doc, panel, expected, read)
