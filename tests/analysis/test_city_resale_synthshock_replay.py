"""Cross-check twin signs and month-matched comparisons by direct panel joins."""

from collections import defaultdict
from statistics import fmean

import pytest

from tests.analysis.test_city_resale_synthrate_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthrate_replay import (
    MIRROR,
    SPAN,
    cap_values,
    check_scores,
    combine,
    faster,
    references,
    transitions,
)
from tests.analysis.test_city_resale_synthrate_replay import PARENT as BASE
from tests.analysis.test_city_resale_synthrate_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-synthshock-20261216-v1.json"
SHA = "1f0ab1ea730fa9262997d4f798cb2facc31dad3315cef2ea75b61e5bb19659c9"
TWIN = "city-resale-votetwin-20261215-v1.json"


def compare(result, first, second, turn):
    rows = []
    levels = {}
    for t in sorted({r["origin"] for r in first}):
        batches = []
        for tag in "012":
            by = []
            for batch in (first, second):
                data = {}
                for r in batch:
                    if r["origin"] != t or r["cap"] >= 0 or tag not in r["votes"]:
                        continue
                    if turn and [v["T"] for v in r["pair"]] != [1, -1]:
                        continue
                    data[r["city"]] = sign(r["y"])
                by.append(data)
            if all(by):
                rows.append([t, tag, *by])
                batches.append([sum(v.values()) / len(v) for v in by])
        if batches:
            levels[t] = [fmean(batch[i] for batch in batches) for i in range(2)]
    assert result["rows"] == rows and levels.keys() == result["monthly"].keys()
    for t, v in levels.items():
        assert result["monthly"][t] == pytest.approx(v)
    expected = (
        [fmean(v[i] for v in levels.values()) for i in range(2)] if levels else []
    )
    assert result["average"] == pytest.approx(expected)
    variants = []
    for start in range(ix("2012-01"), ix("2026-06")):
        kept = [b - a for t, (a, b) in levels.items() if not 0 <= ix(t) - start < 6]
        if kept:
            variants.append(fmean(kept))
    if len(levels) > 1:
        assert result["drop_six"] == pytest.approx(min(variants))
    else:
        assert result["drop_six"] is None


def check_parts(q):
    totals = defaultdict(list)
    for r in q["ledger"]:
        a = set(r["actions"])
        if "B" not in a:
            continue
        totals["turn" if "P" in a else "positive" if "D" in a else "other"].append(
            r["net"]
        )
        name = {
            frozenset("PC"): "PC",
            frozenset("P"): "P",
            frozenset("C"): "C",
            frozenset(): "neither",
        }[frozenset(a & set("PC"))]
        totals[name].append(r["net"])
    assert q["parts"] == {k: [len(v), sum(v)] for k, v in totals.items()}


def validate(r, old, fs, s, origins, peers, twin):
    t, k = r["origin"], r["city"]
    i = origins.index(t)
    for key in (
        "issued",
        "month",
        "origin",
        "city",
        "R",
        "cap",
        "value",
        "overlap",
        "net",
        "adverse",
        "stage",
        "y",
    ):
        assert r[key] == old[key]
    pair = []
    for j in (i - 1, i):
        f = twin[j]["cities"][k]["forecast_pct"]
        pair.append({a: sign(f[a]) for a in "LT"})
    assert pair == r["pair"]
    rates = {}
    if i >= 22:
        for n in range(3):
            if k in peers and k not in peers[n::3]:
                continue
            pool = set(peers) - set(peers[n::3])
            assert len(pool) == 32 and k not in pool
            rates[str(n)] = transitions(s, origins[i - 3 : i + 1], pool, fs)
    eligible = [n for n, v in rates.items() if faster(v)]
    assert r["rates"] == rates and r["votes"] == eligible
    mask = ""
    if len(eligible) > len(rates) / 2:
        mask = ("P" if [v["T"] for v in pair] == [1, -1] else "") + "B"
        if [v["L"] for v in pair] == [1, -1]:
            mask += "C"
        if pair[-1]["T"] > 0:
            mask += "D"
    assert r["mask"] == mask and r["actions"] == ("" if r["cap"] > 0 else mask)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthshock():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    prev, mirror, span, base, twins = map(read, (PARENT, MIRROR, SPAN, BASE, TWIN))
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        peers = sorted(g["groups"]["other48"])
        origins = [w["origin"] for w in g["windows"]]
        twin = twins[s]["windows"]
        for w, v in zip(g["windows"], twin, strict=True):
            for key in ("origin", "issued_on", "reference_month"):
                assert w[key] == v[key]
            assert w["cities"].keys() == v["cities"].keys()
            for k, cell in v["cities"].items():
                f = cell["forecast_pct"]
                assert f["L"] == w["cities"][k]["forecast_pct"]["L"]
                if k in g["groups"]["market16"]:
                    assert f["L"] == f["T"]
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            references(values, prev[s][group], {"rate": "P", "quarter": "C"})
            references(values, base[s][group], {"fold": "D"})
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            for r, old in zip(q["ledger"], prev[s][group]["ledger"], strict=True):
                validate(r, old, fs, s, origins, peers, twin)
                for a in r["actions"]:
                    values[r["origin"], r["city"]][a] = r["value"]
            pairs[group].extend(rows.values())
            check_parts(q)
            check_scores(q, seq, keys, values, truth, rows)
        for tag, z in results[s]["comparison"].items():
            compare(
                z,
                results[s]["other48"]["ledger"],
                results[s]["market16"]["ledger"],
                tag == "turn",
            )
    for group, rows in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
