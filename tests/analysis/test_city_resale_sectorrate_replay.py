"""Quarter indexes and integer basis points independent of production snapshots."""

import pytest

from tests.analysis.test_city_resale_sectorwatch_replay import LAST as PARENT
from tests.analysis.test_city_resale_sectorwatch_replay import (
    ROOT,
    independent,
    ix,
    load,
    sign,
    table,
    timeline,
)
from tests.analysis.test_city_resale_sectorwatch_replay import SHA as PARENT_SHA

LAST = "city-resale-sectorrate-20261216-v1.json"
SHA = "de059442324d82c824b24e9d5e707a926e440079f57b1bb67ff1479aeb3cc9a4"
RATES = "docs/analysis/six-month/CITY_RESALE_MORTGAGECOST_SOURCES_20261215.csv"


def curve(issued):
    data = {
        ix(r["quarter"][:4] + "-" + str(int(r["quarter"][-1]) * 3).zfill(2)): r
        for r in table(RATES)
        if r["rate_pct"]
    }
    result = {}
    for t, day in issued.items():
        result[t] = None
        visible = {m: r for m, r in data.items() if r["strict"] < day}
        if not visible:
            continue
        j = max(visible)
        if j < ix(t) - 5 or j - 6 not in visible or j - 3 not in visible:
            continue
        chain = [visible[i] for i in (j - 6, j - 3, j)]
        x, y, z = [int(r["rate_pct"].replace(".", "")) for r in chain]
        assert (
            max(r["strict"] for r in chain)
            < day
            < min(r["retrieved"][:10] for r in chain)
        )
        result[t] = {
            "quarters": [r["quarter"] for r in chain],
            "by": max(r["strict"] for r in chain),
            "diff": [y - x, z - y],
        }
    return result


def joint(data, issued, clock):
    times = timeline(data, issued, clock)
    loan = curve(issued)
    for t, info in times.items():
        r = info["rate"] = loan[t]
        used = "P" in info["actions"]
        if not r or r["diff"][1] < 2:
            mask = "D" if used else ""
        elif r["diff"][0] < 2:
            mask = "PBCD" if used else "C"
        else:
            mask = "BD" if used else ""
        info["actions"] = mask
    return times


def audit(z, group, clock, seq, issued, keys, values, truth):
    curve_by_t = curve(issued)
    if clock == "paired":
        expected = {}
        for t in seq:
            r = curve_by_t[t]
            if not r or not r["diff"][0] < 2 <= r["diff"][1]:
                continue
            rows = [sign(truth[t, k]) for k in keys if values[t, k]["cap"] > 0]
            expected.setdefault(r["quarters"][-1], {})[t] = [len(rows), -sum(rows)]
        assert z["unconditional"][group] == expected
    q = z[clock][group]
    active = [r for r in q["ledger"] if "P" in r["actions"]]
    keys_used = [curve_by_t[r["origin"]]["quarters"] for r in active]
    reports = {k for chain in keys_used for k in chain}
    effect = {
        k: sum(
            r["net"] for r, chain in zip(active, keys_used, strict=True) if k in chain
        )
        for k in reports
    }
    drop = min(
        sum(
            r["net"]
            for r, chain in zip(active, keys_used, strict=True)
            if k not in chain
        )
        for k in reports | {None}
    )
    assert q["stress"] == {
        "drop": drop,
        "distinct": len({r[-1] for r in keys_used}),
        "by_report": effect,
    }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_sectorrate():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    independent(doc, joint, audit)
