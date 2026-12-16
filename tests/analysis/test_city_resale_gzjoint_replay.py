"""Independent joint replay from published days, district totals and interval corners."""

import csv
from datetime import date
from fractions import Fraction
from hashlib import sha256
from itertools import product

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_gzshare_replay import LAST as PARENT
from tests.analysis.test_city_resale_gzshare_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gzshare_replay import months, rebuild

LAST = "city-resale-gzjoint-20261216-v1.json"
SHA = "848932b99f4f25971a83c2c21893b9fce77e81cccc8f6431fece253c00723e4e"


def read(doc, file):
    key = "docs/analysis/six-month/" + file
    data = (ROOT.parents[1] / key).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][key]
    return {ix(r["month"]): r for r in csv.DictReader(data.decode().splitlines())}


def combined(rows, area):
    n = sum(int(r["units"]) for r in rows)
    d = sum(
        1 + (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days
        for r in rows
    )
    cells = {}
    for k in list(rows[0])[6:17]:
        count = sum(int(r[k]) for r in rows)
        amount = sum(int(area[ix(r["month"])][k]) for r in rows)
        cells[k] = (
            Fraction(count, n),
            Fraction(amount - 1, count),
            Fraction(amount + 1, count),
        )
    assert len(cells) == 11
    return Fraction(n, d), cells


def confirm(t, issue, lag, reg, area):
    p = max(
        i
        for i, r in reg.items()
        if i < ix(t)
        and (date.fromisoformat(issue) - date.fromisoformat(r["public_by_day"])).days
        > lag
    )
    if ix(t) - p > 2:
        return None, "stale", False
    m = reg[p]["month"]
    if p not in area:
        return m, "missing_area", False
    seq = [reg[i] for i in range(p - 3, p + 1)]
    assert all(
        (date.fromisoformat(issue) - date.fromisoformat(r["public_by_day"])).days > lag
        for r in seq
    )
    if len({r["end"][-2:] == "25" for r in seq}) > 1:
        return m, "scope", False
    before, x = combined(seq[:2], area)
    after, y = combined(seq[2:], area)
    larger = [k for k in x if y[k][1] > x[k][2]]
    floor = sum((x[k][0] + y[k][0]) * (y[k][1] - x[k][2]) for k in x)
    return m, "ok", after > before and floor > 0 and len(larger) >= 6


def votes(row, arm):
    if row["source"] != "used":
        return "missing"
    possible = set()
    for a, b, c, d in product(*["-0+" if x == "?" else x for x in row["shares"]]):
        big = b == c == d == "+"
        small = a == "-"
        possible.add({"P": big and small, "B": big, "C": small}[arm])
    return "unknown" if len(possible) > 1 else "trigger" if True in possible else "no"


def compare(z, moves, labels):
    def stats(r, ts):
        assert r["n"] == len(ts)
        assert r["rescued"] == sum(labels[t, "广州"] > 0 for t in ts)
        assert r["harmed"] == sum(labels[t, "广州"] < 0 for t in ts)
        assert r["net"] == r["rescued"] - r["harmed"]

    selected = {t: v["广州"] for t, v in moves.items() if "D" in v["广州"]["actions"]}
    for a, r in z["agreement"].items():
        acts = [t for t, q in selected.items() if a in q["actions"]]
        stats(r["all"], acts)
        stats(
            r["same_month"],
            [t for t in acts if selected[t]["month"] == selected[t]["register"]],
        )
        stats(
            r["outside"],
            [t for t in acts if t[:7] not in ("2025-12", "2026-01", "2026-02")],
        )
        first = {}
        for t in sorted(acts):
            first.setdefault(selected[t]["register"], t)
        stats(r["unique"], list(first.values()))
        if a == "D":
            continue
        lo = hi = r["all"]["net"]
        for reason in ("no", "unknown", "missing"):
            group = [t for t, q in selected.items() if q["votes"][a] == reason]
            stats(r["veto"][reason], group)
            if reason != "no":
                lo -= sum(labels[t, "广州"] < 0 for t in group)
                hi += sum(labels[t, "广州"] > 0 for t in group)
                assert [lo, hi] == r[reason]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gzjoint():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    reg = read(doc, "CITY_REGISTERED_GZ_SOURCES_20261213.csv")
    area = read(doc, "CITY_RESALE_UNITMIX_GZ_20261215.csv")
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        for lag, target in [(0, z), (7, z["delayed"])]:
            rows, _ = rebuild(g, dates, prices, lag, False, months())
            moves = {}
            for t, row in rows.items():
                m, state, ok = confirm(t, issued[t], lag, reg, area)
                r = dict(row, register=m, state=state, actions="")
                if ok:
                    r["votes"] = {a: votes(row, a) for a in "PBC"}
                    r["actions"] = (
                        "".join(a for a in "PBC" if r["votes"][a] == "trigger") + "D"
                    )
                moves[t] = {"广州": r}
            assert target["rows"] == moves
            verify_stats(target, g, labels, moves)
            compare(target, moves, labels)
            if not lag:
                verify_loss(target, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
