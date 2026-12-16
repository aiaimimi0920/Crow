"""Independent bulletin clock, balance identities, local matches and all-city scores."""

import json
from calendar import monthrange
from datetime import date, timedelta
from hashlib import sha256
from math import fsum

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_quartileedge_replay import LAST as PARENT
from tests.analysis.test_city_resale_quartileedge_replay import SHA as PARENT_SHA

LAST = "city-resale-provident-20261216-v1.json"
SHA = "6a0f00347bc277a2f2efef3de78c31efc016cddf55c74227bb9d3a2462273c3a"


def sign(v):
    return int(v > 0) - int(v < 0)


def books(doc):
    sheet = "docs/analysis/six-month/CITY_RESALE_PROVIDENT_SOURCES_20261216.json"
    raw = (ROOT.parents[1] / sheet).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][sheet]
    records = {}
    for k, data in json.loads(raw).items():
        records[k] = {}
        for item in data["sources"]:
            posted = max(
                date.fromisoformat(item["listed"]),
                date.fromisoformat(item["url"].split("/")[-1][1:9]),
            )
            assert str(posted) == item["posted"] < item["retrieved"]
            for v in item["values"]:
                if k == "厦门":
                    d = date.fromisoformat(v["day"])
                    due = v["loan"] + (v["subsidy"] if v["mode"] == "separate" else 0)
                    x = due * 20000
                    lo, hi = [(2 * v["rate_bp"] + i) * v["balance"] for i in (-1, 1)]
                    assert (lo <= x <= hi) == v["matches"]
                    assert v["eligible"] == (
                        d.day == monthrange(d.year, d.month)[1] and lo <= x <= hi
                    )
                assert ix(v["month"]) not in records[k]
                records[k][ix(v["month"])] = (posted, v)
    return records


def reconstruct(records, w, days):
    result = {}
    for k, series in records.items():
        seen = {
            m: v
            for m, (d, v) in series.items()
            if str(d + timedelta(days=days)) < w["issued_on"]
        }
        m = ix(w["origin"]) - 1
        if m not in seen:
            m -= 1
        result[k] = None
        quarter = []
        for j in (m, m - 12):
            if any(not seen.get(n, {}).get("eligible") for n in (j, j - 3)):
                break
            if any(seen.get(n, {}).get("subsidy", 0) for n in range(j - 3, m + 1)):
                break
            end, start = seen[j], seen[j - 3]
            quarter.append(
                (
                    end["rate_bp"] - start["rate_bp"],
                    end.get("loan", 0) - start.get("loan", 0),
                    start.get("balance", 0),
                )
            )
        if not quarter:
            continue
        q, delta, den = quarter[0]
        chg = fixed = None
        if len(quarter) == 2:
            q0, delta0, den0 = quarter[1]
            chg = q - q0
            if den:
                fixed = sign(delta * den0 - delta0 * den)
        level = seen[m]["rate_bp"]
        result[k] = {
            "month": seen[m]["month"],
            "q": q,
            "loan": sign(delta) if den else None,
            "fixed": fixed,
            "change": chg,
            "votes": {
                "P": sign(q) if chg and sign(q) == sign(chg) else 0,
                "B": sign(q),
                "C": int(q < 0 and level < 8000) - int(q > 0 and level >= 9000),
            },
        }
    return result


def detail(g, z, labels, moves, city):
    ref = z["detail"][city]
    expected = {
        (t, k)
        for t, row in moves.items()
        for k, v in row.items()
        if k == city and set(v["actions"]) & set("PBC")
    }
    ledger = {(r["origin"], r["city"]): r for r in ref["rows"]}
    assert expected == ledger.keys()
    for (t, k), r in ledger.items():
        w = next(w for w in g["windows"] if w["origin"] == t)
        f = {c: s["forecast_pct"]["A"] for c, s in w["cities"].items()}
        assert r["lead"] == (r["month"] > w["reference_month"])
        assert r["net"] == -sign(f[k] * labels[t, k])
        choices = set(g["groups"]["other48"]) - {"厦门", "福州"}
        nearest = sorted((abs(f[c] - f[k]), c) for c in choices if f[c] * f[k] > 0)[:3]
        assert [c for _, c in nearest] == r["controls"]
        if len(nearest) == 3:
            gap = (
                sum(
                    sign(f[c] * labels[t, c]) - sign(f[k] * labels[t, k])
                    for _, c in nearest
                )
                / 3
            )
            assert r["gap"] == pytest.approx(gap)
        else:
            assert r["gap"] is None
    for a in "APBC":
        for period, n in (("all", 156), ("recent", 70)):
            err = []
            hits = 0
            cov = 0
            for w in g["windows"][-n:]:
                t = w["origin"]
                x = w["cities"][city]["forecast_pct"]["A"]
                if a in moves.get(t, {}).get(city, {}).get("actions", ""):
                    x *= -0.5
                hits += sign(x) == sign(labels[t, city])
                cov += x != 0
                err.append(abs(x - labels[t, city]))
            v = ref[period][a]
            assert (hits, cov) == (v["hits"], v["directional_n"])
            assert abs(fsum(err) / n - v["mae_pp"]) < 1e-10
        if a == "A":
            continue
        chosen = [v for v in ledger.values() if a in v["actions"]]
        for tag, flag in (("summary", None), ("newer", True), ("older", False)):
            nets = [v["net"] for v in chosen if flag is None or v["lead"] == flag]
            assert (len(nets), sum(nets)) == (ref[a][tag]["n"], ref[a][tag]["net"])
        gaps = [v["gap"] for v in chosen if v["gap"] is not None]
        assert len(gaps) == ref[a]["matched"]
        if gaps:
            assert ref[a]["gap"] == pytest.approx(sum(gaps) / len(gaps))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_provident():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    records = books(doc)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        for days, z in ((0, current), (7, current["delay"])):
            moves = {}
            for w in g["windows"]:
                t = w["origin"]
                assert w["issued_on"] < doc["first_fund_retrieval"][:10]
                votes = reconstruct(records, w, days)
                assert votes == z["signals"][t]
                for k, c in w["cities"].items():
                    f = c["forecast_pct"]["A"]
                    flags = ""
                    if votes.get(k):
                        flags = "".join(
                            a for a in "PBC" if f * votes[k]["votes"][a] < 0
                        )
                    if (
                        k != "厦门"
                        and votes["厦门"]
                        and f * votes["厦门"]["votes"]["P"] < 0
                    ):
                        flags += "D"
                    if flags:
                        moves.setdefault(t, {})[k] = {"actions": flags}
            assert moves == z["rows"]
            verify_stats(z, g, labels, moves)
            for k in records:
                detail(g, z, labels, moves, k)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
