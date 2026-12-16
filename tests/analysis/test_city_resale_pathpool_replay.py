"""Rebuild rates by slicing immutable labels per target, not by subtracting votes."""

from collections import Counter, defaultdict
from fractions import Fraction as Q
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathrisk_replay import (
    GROUPS,
    fraction,
    history,
    verify_alert,
)

LAST = "city-resale-pathpool-20261216-v1.json"
SHA = "892daad2277c6428cccb90f754102396874dc9b46923085ebd31936ebca4e5ad"


def decisions(a, b, base):
    def enough(values):
        return fraction(values) if len(values) >= 6 else None

    p, q = enough(list(a.values())), enough(list(b.values()))
    common = a.keys() & b.keys()
    vals = [
        p,
        q,
        enough(base),
        enough([a[j] for j in common]),
        enough([b[j] for j in common]),
    ]
    actions = ""
    if p and p > Q(1, 2):
        for start in range(min(a) - 11, max(a) + 1):
            keep = [v for j, v in a.items() if not start <= j < start + 12]
            if len(keep) < 6 or fraction(keep) <= Q(1, 2):
                break
        else:
            actions += "P"
        actions += "B"
        if q and q > Q(1, 2):
            actions += "C"
    if p is not None and q is not None and (p + q) / 2 > Q(1, 2):
        actions += "D"
    return [
        actions,
        len(a),
        len(b),
        len(common),
        *[None if x is None else str(x) for x in vals],
    ], vals


def check(panel, stage, z, series, old):
    dates, prices = series
    states, banks = history(panel, stage, dates, prices)
    g = panel[stage]
    groups = g["groups"]
    seq = g["windows"]
    targets = []
    for w in seq:
        t = ix(w["origin"])
        targets.append(
            {
                k: (prod(prices[t + h][k] for h in range(1, 7)) - 10**18) / 10**16
                for k in w["cities"]
            }
        )
    stats = defaultdict(list)
    alerts = defaultdict(lambda: defaultdict(list))
    overlap = defaultdict(Counter)
    support = defaultdict(Counter)
    for k in groups["joint"] + groups["market16"]:
        a, b = (
            ("market16", "donors")
            if k in groups["market16"]
            else ("donors", "market16")
        )
        peers = set(groups[a]) - {k}
        assert not peers.intersection(groups["primary"] + groups["external"])
        samples = defaultdict(dict)
        naive = {}
        for j, features in enumerate(states):
            grouped = defaultdict(list)
            for other in peers.intersection(features):
                key = features[other]
                grouped[key].append(key[0] * sign(targets[j][other]) < 0)
            if grouped:
                naive[j] = fraction([x for batch in grouped.values() for x in batch])
                for key, rows in grouped.items():
                    samples[key][j] = fraction(rows)
        for i, w in enumerate(seq):
            if k not in w["cities"]:
                continue
            t = ix(w["origin"])
            y = targets[i][k]
            f = w["cities"][k]["forecast_pct"]["A"]
            n = sign(f)
            record = z["forecasts"][i]
            key = states[i].get(k)
            flags = ""
            if key:
                end = i - 7 - (t - ix(w["reference_month"]))
                assert dates[ix(seq[end]["origin"]) + 6] < w["issued_on"]
                left = {j: v for j, v in samples[key].items() if j <= end}
                right = {j: v[0] for j, v in banks[b][key].items() if j <= end}
                row, values = decisions(
                    left, right, [v for j, v in naive.items() if j <= end]
                )
                assert row == record["rows"][k]
                flags = row[0]
            else:
                assert k not in record["rows"]
            for group in GROUPS:
                if k not in groups[group] or (group != "primary" and i < 19):
                    continue
                if key:
                    prior = old[i]["rows"].get(k)
                    name = ("cross" if prior and "P" in prior[-1] else "") + (
                        "same" if "P" in flags else ""
                    )
                    if name:
                        overlap[group, name].update(n=1, net=-n * sign(y))
                    support[group].update(
                        states=1,
                        same=int(values[0] is not None),
                        cross=int(values[1] is not None),
                    )
                    if None not in values[:2]:
                        for label in (
                            ["all", "matched"] if values[3] is not None else ["all"]
                        ):
                            alerts[group, label][t, n].append(
                                (*values, n * sign(y) < 0)
                            )
                outside = not any(
                    m // 12 in (2014, 2018, 2021) or ix("2023-05") <= m <= ix("2023-08")
                    for m in range(t - 5, t + 6)
                )
                for arm in "PBCD":
                    val = -f / 2 if arm in flags else f
                    for tag, use in (
                        ("all", True),
                        ("recent", i >= 105),
                        ("outside", outside),
                    ):
                        if use:
                            stats[group, tag, arm].append(
                                (sign(val) == sign(y), bool(sign(val)), abs(val - y))
                            )
    keys = ["same", "cross", "naive", "same_matched", "cross_matched"]
    for group in GROUPS:
        r = z["audit"][group]["comparison"]
        assert support[group] == r["counts"]
        assert {k: v for (g0, k), v in overlap.items() if g0 == group} == r["overlap"]
        for tag in ("all", "matched"):
            blocks = alerts[group, tag]
            for name, ref in r[tag].items():
                col = keys.index(name)
                verify_alert(blocks, ref, col)
                for field, index in (("predicted", col), ("actual", -1)):
                    val = (
                        fsum(
                            float(x[index]) for batch in blocks.values() for x in batch
                        )
                        / ref["n"]
                    )
                    assert abs(val - ref[field]) < 1e-12
    for (group, tag, arm), data in stats.items():
        slot = z["audit" if tag == "outside" else "results"][group][tag]
        score = slot["scores"][arm]
        h, n, e = zip(*data, strict=True)
        assert (len(data), sum(h), sum(n)) == (
            slot["n"],
            score["hits"],
            score["directional_n"],
        )
        assert abs(fsum(e) / len(data) - score["mae_pp"]) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_leave_city_out_replay():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    old = read("city-resale-pathrisk-20261216-v1.json")["publication_proxy"]
    series = tables(read)
    for stage, z in doc["publication_proxy"].items():
        check(panel, stage, z, series, old[stage]["forecasts"])
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
