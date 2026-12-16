"""Direct gap-day matching from raw cents, turnover registers and dated bulletins."""

from datetime import date
from fractions import Fraction

import pytest

from tests.analysis.test_city_resale_citybank_replay import BIG, FACTS
from tests.analysis.test_city_resale_dipcarry_replay import KEYS
from tests.analysis.test_city_resale_dipcarry_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipcarry_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import ROOT, ix, load, sign
from tests.analysis.test_city_resale_landentry_replay import check_stats, sheet
from tests.analysis.test_city_resale_volhold_replay import LAST as VOLUME
from tests.analysis.test_city_resale_volhold_replay import verify_sources
from tests.analysis.test_city_resale_whreach_replay import LAST as WH
from tests.analysis.test_city_resale_whreach_replay import tables

LAST = "city-resale-dipclock-20261216-v1.json"
SHA = "fa21d4f0e07c376df6d26954e8ed85c26824281c1e2cd12b497187d81c0b7cd5"


def balances(data, left, t):
    new = [d for d in data["days"] if left < d < t]
    old = [d for d in data["days"] if d < left][-len(new) :]
    if not new or len(old) != len(new):
        return None
    keep = {
        k: b["cents"]
        for k, b in data["banks"].items()
        if all(d in b["cents"] for d in new + old)
        and sum(d < old[0] for d in b["cents"]) >= 21
    }
    if not BIG <= keep.keys() or len(keep) < len(BIG) + 3:
        return None

    def vote(day, group):
        values = sorted(Fraction(*reversed(keep[k][day])) for k in group)
        i = len(values) // 2
        return sign(values[i] + values[-1 - i] - 2)

    result = {"days": len(old)}
    for label, seq in (("old", old), ("new", new)):
        result[label] = [
            sum(vote(d, pool) for d in seq) for pool in (BIG, keep.keys() - BIG)
        ]
    return result


def fresh(doc):
    def read(n):
        return load(n, doc["inputs"][n])

    votes = verify_sources(read(VOLUME))
    books, _ = tables(doc)
    districts = read(WH)["publication_proxy"]["initial"]["0"]["states"]
    monthly = read("city-resale-monthly-20261214-v1.json")["monthly"]
    weekly = sheet(
        doc, "docs/analysis/six-month/CITY_RESALE_PULSE_SOURCES_20261214.json"
    )["reports"]

    def collect(left, t, k):
        items = votes[t].get(k, {})
        found = {}
        for source, value in items.items():
            if source == "district":
                m = ix(districts[t][k]["month"])
                d = str(date.fromordinal(max(books[k][j][0] for j in (m, m - 1))))
            elif source == "weekly":
                options = []
                for b in weekly:
                    if b["status"] == "candidate" and b["date"][:7] == t[:7]:
                        ready = max(
                            b[j]
                            for j in (
                                "issued",
                                "linked",
                                "visible",
                                "date",
                                "created",
                                "modified",
                            )
                        )
                        options.append(
                            (int(t[5:7]) == b["month"], b["issued"], ready, b["id"])
                        )
                d = max(options)[2]
            elif source == "monthly":
                d = next(r["ready"] for m, r in monthly.items() if ix(m) + 2 == ix(t))
            else:
                continue
            if left < d < t:
                found[source] = [d, value]
        return sorted(items), found

    return collect


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipclock():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    src = load(PARENT, PARENT_SHA)["publication_proxy"]
    collect = fresh(doc)
    data = sheet(doc, FACTS)
    for name in KEYS:
        q = doc["publication_proxy"]["initial"][name]
        original = src["initial"][name]
        prev = {
            (r["origin"], r["city"]): r["issued"]
            for r in src["revision"][name]["ledger"]
        }
        rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
        assert len(rows) == len(q["ledger"]) == len(original["ledger"])
        for r in original["ledger"]:
            t, k = r["origin"], r["city"]
            x = rows[t, k]
            left = prev[r["source"], k]
            assert left == x["left"] and ix(t) == 1 + ix(r["source"])
            assert r["actions"] == x["prior"]
            assert all(x[a] == r[a] for a in ("net", "adverse", "delta", "source"))
            v = balances(data, left, t)
            assert v == x["market"]
            visible, more = collect(left, t, k)
            assert more == x["fresh"] and visible == x["visible"]
            expected = {"B"}
            if v:
                for key, a in (("new", "P"), ("old", "C")):
                    if all(n > 0 for n in v[key]):
                        expected.add(a)
            if more and all(y for _, y in more.values()):
                expected.add("D")
            assert set(x["actions"]) == expected
        for mode in "PBC":
            for a in "PBCD":
                group = [
                    r for r in rows.values() if mode in r["prior"] and a in r["actions"]
                ]
                check_stats(group, q[mode]["audit"][a])
                for tag in ("all", "recent"):
                    sample = [
                        r for r in group if tag == "all" or r["origin"][:7] >= "2020-07"
                    ]
                    stats = q[mode][tag]
                    base = original[tag]["scores"]["R"]
                    s = stats["scores"][a]
                    assert s["hits"] == base["hits"] + sum(r["net"] for r in sample)
                    assert s["coverage"] == base["coverage"]
                    assert s["mae"] == pytest.approx(
                        base["mae"] + sum(r["delta"] for r in sample) / stats["n"],
                        abs=1e-10,
                    )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
