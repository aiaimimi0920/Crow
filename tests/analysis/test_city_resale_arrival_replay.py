"""Rebuild report availability and event-time votes independently of the model."""

import csv
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from math import prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathfork_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathfork_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats
from tests.analysis.test_city_resale_pathvolume_replay import by_date, reports

LAST = "city-resale-arrival-20261216-v1.json"
SHA = "844ace496686307659616863e23d09b4eed2da924291f59522d3534e066af383"


def ballots(rows):
    x = {k: v[1] for k, v in rows.items() if v[0] > 0 and v[1] is not None}
    if len(x) < 5:
        return {}
    votes = {}
    for k, j in x.items():
        others = sorted(v for name, v in x.items() if name != k)
        diff = 2 * j - others[len(others) // 2] - others[(len(others) - 1) // 2]
        votes[k] = [sign(j), sign(j) if j * diff > 0 else 0]
    return votes


def sources(doc, read):
    index = {}
    for kind in ("PULSE", "CLOSE"):
        for r in reports(doc, kind):
            if r["status"] == "candidate":
                code = r["id"]
                ready = max(by_date(r), r["visible"], r["linked"])
                index[code] = (r["issued"], ready, "BOC", "wind", ballots(r["rows"]))
    path = "docs/analysis/six-month/CITY_VOLUME_CHAIN_SOURCES_20261213.csv"
    file = ROOT.parents[1] / path
    assert sha256(file.read_bytes()).hexdigest() == doc["sources"][path]
    wow = read("city-resale-stockdrain-source-20261215-v1.json")["weekly_wow_pct"]
    flow = read("city-resale-turnspan-source-20261214-v1.json")["sources"]
    for row in csv.DictReader(file.read_text(encoding="utf8").splitlines()):
        url, ms = row["url"].split("?")
        code = url.split("_")[-2]
        stamp = datetime.fromtimestamp(
            int(ms.split(".")[0]) / 1000, timezone(timedelta(hours=8))
        )
        ready = max(str(stamp.date()), row["listed"], row["cover"], row["file_day"])
        (f,) = [v for v in flow if v["code"] == code]
        assert f["sha256"] == row["sha256"]
        values = {k: [q[0], wow[code][k]] for k, q in f["cities"].items()}
        index[code] = (row["week_end"], ready, "GJ", row["vendor"], ballots(values))
    assert len(index) == len(doc["reports"]) == 216
    for v in doc["reports"]:
        assert (
            tuple(v[k] for k in ("period", "ready", "source", "vendor", "votes"))
            == index[v["code"]]
        )
    return index


def eligible(recs, lower, upper, old):
    pool = {}
    for code, (period, ready, src, vendor, votes) in recs.items():
        if ready >= upper or period < lower or (not old and period == lower):
            continue
        key = src, period
        if key not in pool or pool[key] < (ready, code):
            pool[key] = (ready, code)
    return [pool[t][1] for t in sorted(pool)]


def rebuild(panel, s, recs):
    result = {}
    mixed = []
    for i, w in enumerate(panel[s]["windows"]):
        if i == 0:
            continue
        early = (
            panel["revision"]["windows"][i - 1]
            if s == "initial"
            else panel["initial"]["windows"][i]
        )
        if s == "initial":
            assert early["reference_month"] == w["reference_month"]
        after = early["issued_on"]
        before = w["issued_on"]
        old = eligible(
            recs, str(date.fromisoformat(after) - timedelta(days=14)), after, True
        )
        fresh = eligible(recs, after, before, False)
        groups = {recs[c][2:4] for c in fresh}
        if len(groups) > 1:
            mixed.append(w["origin"])
            continue
        if not groups:
            continue
        ((src, vendor),) = groups
        for k, r in w["cities"].items():
            codes = [c for c in fresh if k in recs[c][4]]
            if not codes:
                continue
            prev = [c for c in old if recs[c][2:4] == (src, vendor) and k in recs[c][4]]
            previous = prev[-1] if prev else None
            a = r["forecast_pct"]["A"]
            b = early["cities"][k]["forecast_pct"]["A"]
            flag = ""
            raw, local = zip(*(recs[c][4][k] for c in codes), strict=True)
            stable = sign(a) * sign(b) > 0
            if stable:
                for arm, seq in (
                    ("P", local),
                    ("B", raw),
                    ("C", local[-1:]),
                    ("D", [recs[previous][4][k][1]] if prev else []),
                ):
                    if seq.count(-sign(a)) > len(seq) / 2:
                        flag += arm
            result.setdefault(w["origin"], {})[k] = {
                "actions": flag,
                "codes": codes,
                "old": previous,
                "stable": stable,
                "equal": stable and a == b,
                "source": src,
                "vendor": vendor,
            }
    return result, mixed


def verify_breakdown(panel, s, rows, labels, z):
    for group, results in z["signal"].items():
        scope = panel[s]["groups"][group]
        for src in ("BOC", "GJ"):
            q = Counter()
            for i, w in enumerate(panel[s]["windows"]):
                t = w["origin"]
                prior = panel[s]["windows"][i - int(s == "initial")]["origin"]
                for k, r in rows.get(t, {}).items():
                    if k not in scope or r["source"] != src:
                        continue
                    q["covered"] += 1
                    if not r["stable"]:
                        continue
                    h = sign(w["cities"][k]["forecast_pct"]["A"])
                    net = -h * sign(labels[t, k])
                    old = -h * sign(labels[prior, k])
                    q["stable"] += 1
                    q["opportunity"] += net == 1
                    q["from_right"] += net - old == 2
                    q["from_wrong"] += net - old == -2
                    q["multi"] += len(r["codes"]) >= 2
                    prefixes = [""]
                    if r["equal"]:
                        prefixes.append("equal_")
                    if r["old"]:
                        prefixes.append("paired_")
                    for prefix in prefixes:
                        if prefix:
                            q[prefix + "n"] += 1
                            q[prefix + "opportunity"] += net == 1
                        for a in r["actions"]:
                            q[prefix + a + "_n"] += 1
                            q[prefix + a + "_net"] += net
            assert Counter(results[src]) == q


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_arrival_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    recs = sources(doc, read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        rows, mixed = rebuild(panel, s, recs)
        assert z["mixed"] == mixed
        assert z["rows"] == rows
        labels = {}
        for w in g["windows"]:
            t = w["origin"]
            assert max(m for m, d in dates.items() if d <= w["issued_on"]) == ix(t) - (
                2 if s == "initial" else 1
            )
            for k in w["cities"]:
                labels[t, k] = (
                    prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
                ) / 10**16
        verify_stats(z, g, labels, rows)
        verify_breakdown(panel, s, rows, labels, z)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
