"""Second event assignment, independent exact counter and all-origin reconstruction."""

import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from math import fsum, lcm, prod

import pytest

from tests.analysis.test_city_resale_deedopen_replay import LAST as PARENT
from tests.analysis.test_city_resale_deedopen_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fanbrake_replay import context
from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load, outcomes

LAST = "city-resale-deeddepth-20261216-v1.json"
SHA = "8d21f58d7705995c1a7ad99a0d75f48726ad309115438e436dc00b7db98b5451"


def check_distribution(ref, group, plan, ws):
    def effect(t, k):
        c = ws[t]["cities"][k]
        y = Fraction(str(c["observed_pct"]))
        f = Fraction(str(c["forecast_pct"]["A"]))
        return abs(y + f / 2 - 2 * min(f, 0)) - abs(y - f)

    # Exact rational values. Count by two independent weighted histograms.
    parts = []
    wanted = 0
    for t, batch in plan.items():
        by_sign = defaultdict(list)
        for k in group:
            by_sign[ws[t]["cities"][k]["forecast_sign"]["A"]].append(k)
        for pool in by_sign.values():
            chosen = [k for k in pool if k in batch and batch[k] != "relief"]
            if not chosen:
                continue
            wanted += sum(effect(t, k) for k in chosen)
            values = [effect(t, k) for k in pool if k not in batch]
            parts.append(Counter(sum(v) for v in combinations(values, len(chosen))))
    if not parts:
        assert ref is None
        return
    # Clear the exact denominators once. Greedy pairwise merging can leave
    # four large pools on one side and build millions of Fraction objects.
    scale = lcm(wanted.denominator, *(v.denominator for p in parts for v in p))
    wanted = int(wanted * scale)
    split = min(
        (set(i) for n in range(len(parts)) for i in combinations(range(len(parts)), n)),
        key=lambda s: max(
            prod(len(p) for j, p in enumerate(parts) if (j in s) == side)
            for side in (True, False)
        ),
    )

    def histogram(side):
        table = Counter({0: 1})
        for i, part in enumerate(parts):
            if (i in split) != side:
                continue
            scaled = [(int(v * scale), n) for v, n in part.items()]
            merged = Counter()
            for v, n in table.items():
                for u, m in scaled:
                    merged[v + u] += n * m
            table = merged
        return table

    left, right = histogram(True), histogram(False)
    other = sorted(right, reverse=True)
    total = 0
    valid = 0
    for v in sorted(left, reverse=True):
        while other and other[-1] + v <= wanted:
            valid += right[other.pop()]
        total += valid * left[v]
    assert ref == {"total": sum(left.values()) * sum(right.values()), "at_most": total}


def sign(x):
    return int(x > 0) - int(x < 0)


def check(g, z, labels, records, lag):
    ws = {w["origin"]: w for w in g["windows"]}
    plan = defaultdict(dict)
    for r in records:
        known = str(date.fromisoformat(r["posted"]) + timedelta(days=lag))
        t = min(
            t
            for t, w in ws.items()
            if w["issued_on"] > known and ix(t) >= ix(r["month"]) - 6
        )
        plan[t][r["city"]] = r["kind"]

    def base(t, k):
        return ws[t]["cities"][k]["forecast_pct"]["A"]

    def delta(t, k):
        f = base(t, k)
        y = labels[t, k]
        return abs(y + f / 2 - 2 * min(f, 0)) - abs(y - f)

    for name in ("primary", "other48", "market16"):
        result = z[name]
        members = set(g["groups"][name])
        check_distribution(result["alternatives"], members, plan, ws)
        rows = {(r["origin"], r["city"]): r for r in result["rows"]}
        assert rows.keys() == {
            (t, k) for t, b in plan.items() for k in b if k in members
        }
        for (t, k), r in rows.items():
            assert (r["kind"], r["forecast"]) == (plan[t][k], base(t, k))
            assert abs(r["actual"] - labels[t, k]) < 1e-9
            assert r["delta"] == pytest.approx(delta(t, k), abs=1e-9)
            earlier = next(j for j in ws if ix(j) == ix(t) - 6)
            assert r["prior"] == pytest.approx(delta(earlier, k), abs=1e-9)
            pool = members.difference(plan[t])
            matches = sorted(
                (abs(base(t, j) - base(t, k)), j)
                for j in pool
                if sign(base(t, j)) == sign(base(t, k))
            )
            near = [j for _, j in matches[:3]]
            assert r["controls"] == near
            if len(near) == 3:
                assert r["matched"] == pytest.approx(
                    sum(delta(t, j) for j in near) / 3, abs=1e-9
                )
            else:
                assert r["matched"] is None
        for tag, kinds in (
            ("transfer", {"open", "shift"}),
            ("open", {"open"}),
            ("original", {"relief"}),
        ):
            chosen = [r for r in rows.values() if r["kind"] in kinds]
            ref = result[tag]
            total = sum(r["delta"] for r in chosen)
            assert ref["n"] == len(chosen)
            assert ref["delta"] == pytest.approx(total)
            assert ref["prior"] == pytest.approx(sum(r["prior"] for r in chosen))
            assert ref["net"] == sum(
                -sign(r["actual"]) for r in chosen if r["forecast"] > 0
            )
            months = {r["origin"] for r in chosen}
            assert ref["months"] == len(months)
            best = max(
                (sum(r["delta"] for r in chosen if r["origin"] != t) for t in months),
                default=0,
            )
            assert ref["drop_best"] == pytest.approx(best)
            premiums = []
            for t in months:
                values = [
                    r["delta"] - r["matched"]
                    for r in chosen
                    if r["origin"] == t and r["matched"] is not None
                ]
                if values:
                    premiums.append(sum(values) / len(values))
            assert len(premiums) == ref["matched_months"]
            if premiums:
                assert ref["premium"] == pytest.approx(sum(premiums) / len(premiums))
            else:
                assert ref["premium"] is None
        for period, n in (("all", 175 if name == "primary" else 156), ("recent", 70)):
            metrics = defaultdict(list)
            for t in sorted(ws)[-n:]:
                for k in members:
                    f, y = base(t, k), labels[t, k]
                    for a in "APBD":
                        v = f
                        if (t, k) in rows:
                            if a in "PB" and f > 0:
                                v = -f / 2
                            if a in "PD" and f < 0:
                                v = f * 1.5
                        metrics[a].append(
                            (int(sign(v) == sign(y)), int(v != 0), abs(y - v))
                        )
            for a, items in metrics.items():
                ref = result[period][a]
                h, c, e = zip(*items, strict=True)
                assert (sum(h), sum(c)) == (ref["hits"], ref["directional_n"])
                assert abs(fsum(e) / len(items) - ref["mae_pp"]) < 1e-9


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_depth():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    events = []
    for stem in ("DEEDOPEN", "DEEDDEPTH"):
        path = f"docs/analysis/six-month/CITY_RESALE_{stem}_SOURCES_20261216.json"
        raw = (ROOT.parents[1] / path).read_bytes()
        assert sha256(raw).hexdigest() == doc["sources"][path]
        events.extend(r for r in json.loads(raw) if r["years"] == 0)
    assert len(events) == 18 and len({r["city"] for r in events}) == 17
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        assert max(w["issued_on"] for w in g["windows"]) < min(
            r["retrieved"][:10] for r in events
        )
        for mode, lag in (("public", 0), ("delay", 7)):
            check(g, doc["publication_proxy"][stage][mode], labels, events, lag)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
