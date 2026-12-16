"""Independent dated validation and exact daily-pace contrasts on original columns."""

from datetime import date
from fractions import Fraction
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_monthtail_replay import LAST as PARENT
from tests.analysis.test_city_resale_monthtail_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_monthtail_replay import check_opportunity, reports
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-mtdpace-20261216-v1.json"
SHA = "7eb406bb8c478cbcf8cb2c84356cf6e334cbaf62102669026cdd03d33bef3511"


def checks(index):
    result = {}
    for code, (stamp, ready, vendor, rows) in index.items():
        earlier = sorted(
            (d, b, c)
            for c, (d, b, v, _) in index.items()
            if stamp[:7] == d[:7] and d < stamp and b < ready and v == vendor
        )
        old = earlier[-1][2] if earlier else None
        values = result[code] = {}
        for k, ((cum, _), (week, _, annual, _), _) in rows.items():
            fail = []
            extra = []
            rec = values[k] = {"reject": fail, "prev": None, "extra": extra}
            if not cum:
                fail.append("empty")
            if int(stamp[8:]) >= 7 and cum + 0.5 < week - 0.5:
                fail.append("under_week")
            if old and k in index[old][3]:
                (base, _), (_, _, prev, _), _ = index[old][3][k]
                dm = cum - base - week
                dy = (annual - prev) * 10 - week
                rec.update(
                    prev=old,
                    month_gap=dm,
                    year_gap=dy,
                    both_down=base > cum and prev > annual,
                )
                for key, err, pad in (("month", dm, 1.5), ("year", dy, 10.5)):
                    if err < -pad:
                        fail.append(key)
                    if err > pad and int(stamp[8:]) - int(index[old][0][8:]) == 7:
                        extra.append(key)
    for batch in result.values():
        for k, r in batch.items():
            r["prev_failed"] = (
                r["prev"] is not None and len(result[r["prev"]][k]["reject"]) > 0
            )
    return result


def choose(index, t, cut):
    picks = {}
    for code, (d, b, v, _) in index.items():
        if b < cut and int(d[-2:]) >= 14:
            picks[d, v] = max(picks.get((d, v), ("", "")), (b, code))
    late = [(d, r, c, v) for (d, v), (r, c) in picks.items() if ix(d) == ix(t) - 1]
    if not late:
        return None, None
    d, _, c, v = max(late)
    opt = []
    for (q, u), (_, code) in picks.items():
        gap = abs(int(q[-2:]) - int(d[-2:]))
        if u == v and ix(q) == ix(t) - 2 and gap <= 7:
            opt.append((gap, q, code))
    return min(opt)[2] if opt else None, c


def decide(a, b, h, tick, clean):
    def limits(v):
        x, d, _ = v
        return Fraction(2 * x - 1, 2 * d), Fraction(2 * x + 1, 2 * d)

    daily = int(limits(a)[1] < limits(b)[0]) - int(limits(a)[0] > limits(b)[1])
    trend = sign(b[2] - a[2]) if abs(b[2] - a[2]) >= 2 else 0
    act = ""
    if sign(tick - 1000) == h:
        if clean:
            act = (
                ("P" if daily == trend == -h else "")
                + ("B" if daily == -h else "")
                + ("C" if trend == -h else "")
            )
        if daily == trend == -h:
            act += "D"
    return {
        "actions": act,
        "daily": daily,
        "trend": trend,
        "yoy": b[2],
        "clean": clean,
        "tick": tick,
    }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_pace():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    index = reports(doc, read)
    quality = checks(index)
    assert doc["quality"] == quality
    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read("city-resale-arrival-20261216-v1.json")["publication_proxy"]
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        exposed = []
        for t, rows in prior[stage]["rows"].items():
            for k, row in rows.items():
                if row["source"] == "GJ":
                    bad = [j for j in row["codes"] if quality[j][k]["reject"]]
                    if bad:
                        exposed.append([t, k, bad, row["actions"]])
        assert z["exposed"] == exposed
        moves = {}
        batches = {}
        labels = {}
        outcomes = {}
        for i, w in enumerate(g["windows"]):
            t = w["origin"]
            m = ix(t)
            q = m - 1 - int(stage == "initial")
            assert w["issued_on"] == (t if stage == "initial" else dates[q])
            a, b = choose(index, t, w["issued_on"])
            if b:
                batches[t] = {
                    "old": a,
                    "now": b,
                    "fresh": (
                        date.fromisoformat(index[b][0])
                        - date.fromisoformat(dates[m - 2])
                    ).days
                    > 6,
                }
            for k, c in w["cities"].items():
                ticks = [prices[m + d][k] for d in range(7)]
                y = labels[t, k] = (prod(ticks[1:]) - 10**18) / 10**16
                if not a or any(k not in index[u][3] for u in (a, b)):
                    continue
                h = sign(c["forecast_pct"]["A"])
                prev = panel["revision"]["windows"][i - 1]["cities"][k]
                if not h or sign(prev["forecast_pct"]["A"]) != h:
                    continue
                first, last = [
                    (index[u][3][k][0][0], int(index[u][0][-2:]), index[u][3][k][0][1])
                    for u in (a, b)
                ]
                if not first[0] or not last[0]:
                    continue
                clean = not (quality[a][k]["reject"] or quality[b][k]["reject"])
                r = decide(first, last, h, prices[q][k], clean)
                moves.setdefault(t, {})[k] = r
                if clean:
                    outcomes[t, k] = (
                        h * sign(y),
                        h * sign(prod(ticks[:-1]) - 10**18),
                        r["actions"],
                    )
        assert batches == z["batches"] and moves == z["rows"]
        verify_stats(z, g, labels, moves)
        for group, q in z["signal"].items():
            valid = {
                (t, k): r for (t, k), r in outcomes.items() if k in g["groups"][group]
            }
            check_opportunity(list(valid.values()), q["clean"])
            up = [moves[t][k]["yoy"] for t, k in valid if moves[t][k]["daily"] == 1]
            assert len(up) == q["positive"] and sum(v < 0 for v in up) == q["below"]
            deltas = []
            for t in batches:
                parts = [[], []]
                for (u, _), (now, old, flags) in valid.items():
                    if t == u:
                        parts[int("P" in flags)].append(int(now < 0 and old > 0))
                if all(parts):
                    deltas.append(mean(parts[1]) - mean(parts[0]))
            assert q["matched"] == {
                "months": len(deltas),
                "new_error_gap": mean(deltas) if deltas else None,
            }
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
