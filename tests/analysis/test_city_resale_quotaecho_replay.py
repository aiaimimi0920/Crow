"""Independent event dates, integer-price controls, returns and error accounting."""

import csv
from hashlib import sha256
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_arrival_replay import LAST as PARENT
from tests.analysis.test_city_resale_arrival_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-quotaecho-20261216-v1.json"
SHA = "e4a3932cb4e3224794fe81fc11a7dd953215ddc388d72e83bcd40fddb3e0547b"
INDEX = "docs/analysis/six-month/CITY_RESALE_QUOTAECHO_SOURCES_20261216.csv"


def verify_news(doc):
    raw = (ROOT.parents[1] / INDEX).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][INDEX]
    rows = list(csv.DictReader(raw.decode().splitlines()))
    assert len(rows) == len(doc["events"]) == 4
    for r in rows:
        k = r["city"]
        event = doc["events"][k]
        assert all(event[a] == v for a, v in r.items())
        assert event["ready"] == ("2020-07-16" if k == "深圳" else "2021-08-06")
        assert event["effective"] == ("2021-08-05" if k == "北京" else "")
        assert event["retrieved"][:10] == "2026-12-16" and event["sign"] == -1
        assert event["url"].endswith("/content_" + r["article"] + ".htm")


def rebuild(g, stage, dates, prices):
    seen = set()
    rows, labels = {}, {}
    for w in g["windows"]:
        t, at = w["origin"], w["issued_on"]
        m = max(j for j, v in dates.items() if v <= at)
        assert ix(w["reference_month"]) == m == ix(t) - (2 if stage == "initial" else 1)
        assert at == (t if stage == "initial" else dates[m])
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
        if "2020-07-16" < at <= "2020-10-16":
            active, day = ["深圳"], "2020-07-16"
        elif "2021-08-06" < at <= "2021-11-06":
            active, day = ["北京", "杭州", "成都"], "2021-08-06"
        else:
            continue
        assert max(dates[m - j] for j in range(12)) <= at
        features = {
            k: [
                prod(prices[m - j][k] for j in range(l)) * 1000 ** (12 - l) - 10**36
                for l in (12, 6, 3)
            ]
            for k in w["cities"]
        }

        def distance(j, city, features=features):
            return sum(
                abs(x - y) for x, y in zip(features[j], features[city], strict=True)
            )

        for k in active:
            r = rows.setdefault(t, {}).setdefault(k, {"edition": day})
            group, other = g["groups"]["joint"], g["groups"]["market16"]
            if k not in group:
                group, other = other, group
            v = sorted(abs(features[j][0]) for j in other)
            threshold = sum(v[len(v) // 2 - 1 : len(v) // 2 + 1])
            for a, field in (("A", "actions"), ("N", "n_actions")):
                positive = [
                    j for j in group if sign(w["cities"][j]["forecast_pct"][a]) == 1
                ]
                eligible = [j for j in positive if features[j][0] > threshold]
                r[field] = "B" if k in positive else ""
                if k not in eligible:
                    continue
                r[field] = (
                    "PB"
                    + ("C" if k == "北京" else "")
                    + ("D" if (k, a) not in seen else "")
                )
                seen.add((k, a))
                ranking = sorted(
                    (distance(j, k), j) for j in eligible if j not in active
                )
                r[a] = [j for _, j in ranking[:3]]
    return rows, labels


def check_batches(g, rows, labels, a, out):
    ledger = []
    for w in g["windows"]:
        t = w["origin"]
        for k, r in rows.get(t, {}).items():
            if a not in r:
                continue
            y = labels[t, k]
            u = w["cities"][k]["forecast_pct"][a]
            q = [labels[t, j] for j in r[a]]
            ledger.append(
                {
                    "origin": t,
                    "city": k,
                    "edition": r["edition"],
                    "first": "D" in r["actions" if a == "A" else "n_actions"],
                    "net": -sign(y),
                    "delta": abs(y + u / 2) - abs(y - u),
                    "control": -sum(map(sign, q)) / len(q) if q else None,
                    "gap": y - fsum(q) / len(q) if q else None,
                }
            )
    for expected, record in zip(ledger, out["ledger"], strict=True):
        assert record == pytest.approx(expected, abs=1e-10)

    def verify(part, stats):
        matches = [r for r in part if r["gap"] is not None]
        assert stats == pytest.approx(
            {
                "n": len(part),
                "matched": len(matches),
                "net": sum(r["net"] for r in part),
                "delta": fsum(r["delta"] for r in part),
                "control": fsum(r["control"] for r in matches),
                "gap": fsum(r["gap"] for r in matches) / len(matches)
                if matches
                else None,
            },
            abs=1e-10,
        )

    for d in ("2020-07-16", "2021-08-06"):
        verify([r for r in ledger if r["edition"] == d], out["batches"][d])
        verify([r for r in ledger if r["edition"] != d], out["drop"][d])
    verify([r for r in ledger if r["first"]], out["first"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_quotaecho_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    verify_news(doc)

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        rows, labels = rebuild(g, s, dates, prices)
        assert rows == z["rows"]
        verify_stats(z, g, labels, rows)
        for a in "AN":
            check_batches(g, rows, labels, a, z["policy"][a])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


if __name__ == "__main__":
    # Explicit, opt-in live check; never contact the publisher during pytest.
    from urllib.request import urlopen

    data = load(LAST, SHA)
    verify_news(data)
    pages = {}
    for event in data["events"].values():
        url = event["url"]
        if url not in pages:
            with urlopen(url, timeout=20) as response:
                assert response.url == url
                pages[url] = response.read()
        content = pages[url]
        assert sha256(content).hexdigest() == event["sha256"]
        assert all(
            x.encode() in content
            for x in (event["anchor"], event["edition"], event["city"])
        )
    print("verified", len(pages), "editions and", len(data["events"]), "events")
