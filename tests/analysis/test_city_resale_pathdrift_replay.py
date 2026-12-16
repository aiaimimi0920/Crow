"""Use direct trailing calendar slices and the independently checked expanding rates."""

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

LAST = "city-resale-pathdrift-20261216-v1.json"
SHA = "9c518b6dcdf47a0026d6066526524298ba9caf6653ff2fc05f68f9dec2a8346c"


def reconstruct(anchor, recent, key, end):
    if not anchor or anchor[4] is None or end < 55:
        return None
    raw, prior = Q(anchor[4]), Q(anchor[6])
    window = recent[end - 35 : end + 1]
    assert len(window) == 36 and all(v[None] for v in window)
    rate = fraction([fraction(v[None]) for v in window])
    delta = raw + rate - prior
    adjusted = sorted((Q(0), delta, Q(1)))[1]
    rows = [fraction(v[key]) for v in window if key in v]
    local = fraction(rows) if len(rows) >= 6 else None
    lag = next(j for j, v in enumerate(reversed(recent[: end + 1])) if key in v)
    flags = set()
    if 2 * adjusted > 1:
        flags.add("B")
        if "P" in anchor[0]:
            flags.add("P")
    if local and 2 * local > 1:
        flags.add("C")
    if {"B", "C"} <= flags:
        flags.add("D")
    return [
        "".join(sorted(flags, key="PBCD".index)),
        lag,
        str(adjusted),
        str(prior),
        str(rate),
        str(raw),
        None if local is None else str(local),
    ]


def verify(panel, stage, z, parent, series):
    dates, prices = series
    states, _ = history(panel, stage, dates, prices)
    g = panel[stage]
    groups = g["groups"]
    seq = g["windows"]
    scores = defaultdict(list)
    alerts = defaultdict(lambda: defaultdict(list))
    stale = defaultdict(Counter)
    labels = []
    for w in seq:
        t = ix(w["origin"])
        labels.append(
            {
                k: (prod(prices[t + h][k] for h in range(1, 7)) - 10**18) / 10**16
                for k in w["cities"]
            }
        )
    for k in groups["joint"] + groups["market16"]:
        pool = set(groups["market16" if k in groups["market16"] else "donors"]) - {k}
        recent = []
        for j, codes in enumerate(states):
            batch = defaultdict(list)
            for other in pool.intersection(codes):
                hit = sign(labels[j][other]) * codes[other][0] < 0
                batch[codes[other]].append(hit)
                batch[None].append(hit)
            recent.append(dict(batch))
        for i, w in enumerate(seq):
            if k not in w["cities"]:
                continue
            t = ix(w["origin"])
            end = i - (9 if stage == "initial" else 8)
            record = z["forecasts"][i]
            assert record["origin"] == w["origin"] and record["last"] == (
                end if end >= 20 else None
            )
            if end >= 20:
                m = ix(seq[end]["origin"]) + 6
                assert dates[m] < w["issued_on"] and m + 1 == ix(w["reference_month"])
            r = reconstruct(parent[i]["rows"].get(k), recent, states[i].get(k), end)
            assert r == record["rows"].get(k)
            y = labels[i][k]
            f = w["cities"][k]["forecast_pct"]["A"]
            hit = sign(y) * sign(f) < 0
            outside = not any(
                q // 12 in (2014, 2018, 2021) or ix("2023-05") <= q <= ix("2023-08")
                for q in range(t - 5, t + 6)
            )
            for group in GROUPS:
                if k not in groups[group] or (group != "primary" and i < 19):
                    continue
                if r:
                    values = [None if x is None else Q(x) for x in r[2:]]
                    for slot in (
                        ["comparison", "recent_comparison"]
                        if i >= 105
                        else ["comparison"]
                    ):
                        if r[1] >= 36:
                            stale[group, slot].update(
                                n=1, actual=int(hit), alerts=int(values[0] >= Q(1, 3))
                            )
                        for label in (
                            ["all", "common"] if values[-1] is not None else ["all"]
                        ):
                            alerts[group, slot, label][t, sign(f)].append(
                                (*values, hit)
                            )
                for arm in "PBCD":
                    val = -f / 2 if r and arm in r[0] else f
                    for tag, use in (
                        ("all", True),
                        ("recent", i >= 105),
                        ("outside", outside),
                    ):
                        if use:
                            scores[group, arm, tag].append(
                                (sign(val) == sign(y), bool(sign(val)), abs(val - y))
                            )
    keys = ["adjusted", "prior", "recent", "raw", "local"]
    for (group, slot, label), blocks in alerts.items():
        section = z["audit"][group][slot]
        assert section["stale"] == stale[group, slot]
        for name, ref in section[label].items():
            col = keys.index(name)
            verify_alert(blocks, ref, col)
            for field, index in (("predicted", col), ("actual", -1)):
                val = (
                    fsum(float(x[index]) for batch in blocks.values() for x in batch)
                    / ref["n"]
                )
                assert abs(val - ref[field]) < 1e-12
    for (group, arm, tag), rows in scores.items():
        slot = z["audit" if tag == "outside" else "results"][group][tag]
        x = slot["scores"][arm]
        h, n, e = zip(*rows, strict=True)
        assert (len(rows), sum(h), sum(n)) == (slot["n"], x["hits"], x["directional_n"])
        assert abs(fsum(e) / len(rows) - x["mae_pp"]) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_trailing_shift_replay():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    parent = read("city-resale-pathpool-20261216-v1.json")["publication_proxy"]
    series = tables(read)
    for stage, z in doc["publication_proxy"].items():
        verify(panel, stage, z, parent[stage]["forecasts"], series)
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
