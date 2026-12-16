"""Reconstruct the signed union and resample complete issue months, not city rows."""

from collections import Counter, defaultdict
from math import fsum

import pytest

from tests.analysis.test_city_resale_labor_replay import (
    BASE,
    GROUPS,
    LAYER,
    MIRROR,
    ROOT,
    SPAN,
    cap_values,
    context,
    load,
    outcomes,
    plans,
    references,
    sign,
)
from tests.analysis.test_city_resale_sectorrate_replay import LAST as PARENT
from tests.analysis.test_city_resale_sectorrate_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_sectorrate_replay import curve, joint
from tests.analysis.test_city_resale_sectorwatch_replay import calendar
from tests.analysis.test_city_resale_streakjoint_replay import check_draws, check_months

LAST = "city-resale-sectorjoint-20261216-v1.json"
SHA = "c7734a8b0df8750a5ece15dfe323f3aace6c37a69fdffd873bcf81ebe21ea089"


def verify_ledger(q, seq, keys, issued, values, truth, data):
    dates = joint(data, issued, "paired")
    strict = joint(data, issued, "strict")
    ledger = []
    for (t, k), v in values.items():
        v["rate"] = v["cap"]
        v["strict"] = v["fold"]
        if v["cap"] > 0:
            assert v["cap"] == v["fold"]
            if t in dates and "P" in dates[t]["actions"]:
                v["rate"] = -v["cap"] / 2
            if t in strict and "P" in strict[t]["actions"]:
                v["strict"] = -v["cap"] / 2
        v["joint"] = v["rate"] if v["cap"] > 0 else v["fold"]
        if v["joint"] != v["cap"]:
            ledger.append(
                {
                    "city": k,
                    "origin": t,
                    "issued": issued[t],
                    "cap": v["cap"],
                    "value": v["joint"],
                    "arm": "rate" if v["cap"] > 0 else "fold",
                }
            )

    def order(r):
        return (r["origin"], r["city"])

    assert sorted(ledger, key=order) == sorted(q["ledger"], key=order)
    for tag, ts in (
        ("all", seq),
        ("recent", seq[-70:]),
        ("late", seq[-52:]),
        ("other", seq),
        ("excluding_known", [t for t in seq if t[:7] not in ("2020-08", "2021-06")]),
    ):
        cells = [(t, k) for t in ts for k in keys if tag != "other" or k != "北京"]
        assert q[tag]["n"] == len(cells)
        for arm in ("J", "cap", "fold", "rate", "joint", "strict"):
            v = q[tag]["scores"][arm]
            assert v["coverage"] == sum(bool(sign(values[j][arm])) for j in cells)
            assert v["hits"] == sum(
                sign(values[j][arm]) == sign(truth[j]) for j in cells
            )
            assert v["mae"] == pytest.approx(
                fsum(abs(values[j][arm] - truth[j]) for j in cells) / len(cells),
                abs=1e-10,
            )
    by_rate = defaultdict(list)
    for t, r in curve(issued).items():
        if r and r["diff"][0] < 2 <= r["diff"][1]:
            by_rate[r["quarters"][-1]].append(t)
    expected = {}
    for name, months in by_rate.items():
        if len(months) > 1 and months[1] in seq:
            t = months[1]
            signs = [sign(truth[t, k]) for k in keys if values[t, k]["cap"] > 0]
            expected[name] = [t, len(signs), -sum(signs)]
    assert expected == q["delay"]


def verify_paired(stats, keys, seq, truth, calls_by_stage):
    for arm, check in stats.items():
        vectors = []
        changes = []
        for s, values in calls_by_stage.items():
            rows = []
            for t in seq:
                batch = []
                for k in keys:
                    row = values[t, k]
                    x, y, z = row["joint"], row[arm], truth[t, k]
                    hit = int(sign(x) == sign(z)) - int(sign(y) == sign(z))
                    batch.append(
                        (hit, abs(x - z) - abs(y - z), sign(x), sign(y), sign(z))
                    )
                rows.append(batch)
            vectors.append(check_months(rows, check[s]))
            changes.append([r[0] for batch in rows for r in batch])
        counts = Counter(zip(*changes, strict=True))
        assert check["both"] == {
            "saved": counts[1, 1],
            "lost": counts[-1, -1],
            "opposite": counts[-1, 1] + counts[1, -1],
        }
        series = [u + v for u, v in zip(*vectors, strict=True)]
        for w in (12, 24):
            check_draws(series, w, check["blocks"][str(w)], len(keys))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_sectorjoint():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    base, mirror, span = map(read, (BASE, MIRROR, SPAN))
    data = calendar()
    results = doc["publication_proxy"]
    truth = outcomes("initial", panel["initial"], prices, dates)
    assert truth == outcomes("revision", panel["revision"], prices, dates)
    for group in GROUPS:
        calls_by_stage = {}
        for s in ("initial", "revision"):
            g = panel[s]
            issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = calls_by_stage[s] = cap_values(
                keys, seq, s, group, fs, mirror, span
            )
            references(values, base[s][group], {"fold": "D"})
            q = results[s][group]
            verify_ledger(q, seq, keys, issued, values, truth, data)
        stats = results["initial"][group]["paired"]
        assert stats == results["revision"][group]["paired"]
        verify_paired(stats, keys, seq, truth, calls_by_stage)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
