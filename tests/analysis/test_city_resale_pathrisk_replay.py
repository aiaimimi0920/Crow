"""Second implementation: direct rolling slices, independent of production functions."""

from collections import Counter, defaultdict
from fractions import Fraction as Q
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_origin_replay import funding, paths

LAST = "city-resale-pathrisk-20261216-v1.json"
SHA = "7119a2174291639a30f81f23a0e6d001007ef0a48e6def1ab1eee7e0ea3a60a8"
GROUPS = ("primary", "joint", "other48", "market16")


def fraction(seq):
    return sum(seq, Q(0)) / len(seq)


def matched(w, path, flow, groups, rows):
    t = ix(w["origin"])
    result = {}
    for group in ("joint", "market16"):
        folds = defaultdict(list)
        for k in groups[group]:
            a = path["initial", t - 1, k][0]
            b = path["revision", t - 1, k]
            c = path["initial", t, k]
            if a and b[0] == b[1] == c[0] == -a:
                fund = flow == a
                assert c[1] == (a if fund else -a)
                folds[a, fund].append((k, b[-1] == a, c[-1] == a))
        for (a, fund), pool in folds.items():
            both = len({v for _, v, _ in pool}) == 2
            for k, early, late in pool:
                flags = ""
                if early and not late and not fund:
                    flags = "PB" if both else "B"
                if not early and late and fund:
                    flags = "CD" if both else "D"
                r = rows.pop((w["origin"], k))
                assert (r["fund"], r["treated"], r["side"], r["actions"]) == (
                    fund,
                    early,
                    -a,
                    flags,
                )
                result[k] = flags
    return result


def contrast(audit, funded):
    blocks = defaultdict(list)
    for r in audit["ledger"]:
        if r["fund"] == funded:
            blocks[r["origin"], r["side"]].append(r)
    z = audit["matched"]["fund" if funded else "other"]
    expected = defaultdict(list)
    for (_, n), group in blocks.items():
        x, y = ([r for r in group if r["treated"] == h] for h in (True, False))
        if not x or not y:
            continue
        for tag in ("current", "previous"):
            expected[tag].append(
                fraction([int(a[tag] == -n) - int(b[tag] == -n) for a in x for b in y])
            )
        closest = []
        for a in x:
            rank = defaultdict(list)
            for b in y:
                rank[abs(Q(str(a["amount"])) - Q(str(b["amount"])))].append(
                    int(a["current"] == -n) - int(b["current"] == -n)
                )
            closest.append(fraction(rank[min(rank)]))
        expected["nearest"].append(fraction(closest))
    for tag, gaps in expected.items():
        assert z["matched"] == len(gaps)
        assert z[tag]["gap"] == float(fraction(gaps))


def history(panel, stage, dates, prices, *, start=20, monthly=False):
    first = stage == "initial"
    g = panel[stage]
    archive = []
    for i, w in enumerate(g["windows"]):
        state = {}
        t = ix(w["origin"])
        m = t - 1 - first
        assert (
            ix(w["reference_month"]) == m and dates[m] <= w["issued_on"] < dates[m + 1]
        )
        if i >= start:
            if monthly:
                x, y = g["windows"][i - 2 : i]
                assert (
                    ix(x["reference_month"]) == m - 2
                    and ix(y["reference_month"]) == m - 1
                )
            else:
                x = g["windows"][i - 1]
                y = panel["revision" if first else "initial"]["windows"][i - first]
            assert x["issued_on"] < y["issued_on"] < w["issued_on"]
            for k, c in w["cities"].items():
                a, b, h = [sign(u["cities"][k]["forecast_pct"]["A"]) for u in (x, y, w)]
                if a * b * h:
                    f = c["forecast_pct"]
                    state[k] = (h, abs(f["A"]) <= 1, a, b, sign(f["N"]) * h < 0)
        archive.append(state)
    pools = {}
    for src in ("donors", "market16"):
        bank = defaultdict(dict)
        for i, features in enumerate(archive):
            batch = defaultdict(list)
            t = ix(g["windows"][i]["origin"])
            for k in g["groups"][src]:
                if k not in features:
                    continue
                key = features[k]
                h = key[0]
                ticks = [prices[t + j][k] for j in range(1, 7)]
                gain = -h * sign(prod(ticks) - 10**18)
                worst = -h * sign(prod(2 * v + h for v in ticks) - 2000**6)
                for code in (key, key[:2]):
                    batch[code].append((gain == 1, worst == 1))
            for key, pairs in batch.items():
                bank[key][i] = tuple(fraction(v) for v in zip(*pairs, strict=True))
        pools[src] = bank
    return archive, pools


def prediction(bank, code, last):
    values = {i: x for i, x in bank[code[:2]].items() if i <= last}
    if len(values) < 6:
        return None
    base = fraction([x[0] for x in values.values()])
    rows = {i: x for i, x in bank[code].items() if i <= last}
    flags = set()
    if base > Q(1, 2):
        flags.add("C")
    rate = None
    if len(rows) >= 6:
        rate = fraction([x[0] for x in rows.values()])
        if rate > Q(1, 2):
            flags.add("B")
            if fraction([x[1] for x in rows.values()]) > Q(1, 2):
                flags.add("D")
            for left in range(min(rows) - 11, max(rows) + 1):
                rest = [v[0] for i, v in rows.items() if not left <= i < left + 12]
                if len(rest) < 6 or fraction(rest) <= Q(1, 2):
                    break
            else:
                flags.add("P")
    return [
        str(base),
        None if rate is None else str(rate),
        len(values),
        len(rows),
        max(rows, default=None),
        "".join(a for a in "PBDC" if a in flags),
    ]


def verify_alert(rows, reference, column):
    pairs = wins = tp = fp = fn = 0
    losses, means = [], []
    for batch in rows.values():
        loss = []
        for row in batch:
            p, v = row[column], row[-1]
            loss.append((float(p) - v) ** 2)
            if p >= Q(1, 3):
                tp += v
                fp += not v
            elif v:
                fn += 1
            if v:
                for other in batch:
                    if not other[-1]:
                        pairs += 1
                        wins += (
                            1 if p > other[column] else 0.5 if p == other[column] else 0
                        )
        losses.extend(loss)
        means.append(fsum(loss) / len(loss))
    assert [reference[k] for k in ("pairs", "tp", "fp", "fn", "n")] == [
        pairs,
        tp,
        fp,
        fn,
        len(losses),
    ]
    assert abs(reference["brier"] - fsum(losses) / len(losses)) < 1e-12
    assert abs(reference["balanced_brier"] - fsum(means) / len(means)) < 1e-12
    assert reference["auc"] == wins / pairs


def check(stage, panel, documents, series, path, records):
    dates, prices = series
    match, risk = documents
    g = panel[stage]
    groups = g["groups"]
    archive, banks = history(panel, stage, dates, prices)
    remaining = {
        (r["origin"], r["city"]): r
        for k in ("joint", "market16")
        for r in match["audit"][k]["ledger"]
    }
    if stage == "initial":
        for group in ("joint", "market16"):
            for funded in (False, True):
                contrast(match["audit"][group], funded)
    alerts = defaultdict(lambda: defaultdict(list))
    bins = {k: Counter() for k in GROUPS}
    stats = defaultdict(list)
    banned = {
        j + h
        for j in range(ix("2014-01"), ix("2023-08") + 1)
        if j // 12 in (2014, 2018, 2021) or j >= ix("2023-05")
        for h in range(1, 7)
    }
    for i, w in enumerate(g["windows"]):
        t, m = ix(w["origin"]), ix(w["reference_month"])
        last = max(
            (
                j
                for j in range(20, i)
                if ix(g["windows"][j]["origin"]) + 6 < m
                and dates[ix(g["windows"][j]["origin"]) + 6] < w["issued_on"]
            ),
            default=-1,
        )
        forecast = risk["forecasts"][i]
        assert forecast["last"] == (last if last >= 0 else None)
        cache, expected = {}, {}
        for k, code in archive[i].items():
            src = "market16" if k in groups["joint"] else "donors"
            if (src, code) not in cache:
                cache[src, code] = prediction(banks[src], code, last)
            if cache[src, code]:
                expected[k] = cache[src, code]
        assert forecast["rows"] == expected
        actions = {}
        if stage == "initial" and i >= 20:
            h, _ = funding(records, m, w["issued_on"])
            actions = matched(w, path, h, groups, remaining)
        outside = banned.isdisjoint(range(t + 1, t + 7))
        for k, c in w["cities"].items():
            f = c["forecast_pct"]["A"]
            rec = expected.get(k)
            y = (prod(prices[j][k] for j in range(t + 1, t + 7)) - 10**18) / 10**16
            assert abs(y - c["observed_pct"]) < 1e-10
            for group in GROUPS:
                if k not in groups[group] or (group != "primary" and i < 19):
                    continue
                if rec and rec[1] is not None:
                    a, b = Q(rec[0]), Q(rec[1])
                    gain = -sign(y) * sign(f)
                    alerts[group][t, sign(f)].append((a, b, gain == 1))
                    if b > Q(1, 2):
                        bins[group][b] += gain
                for j, flags in enumerate((actions.get(k, ""), rec[-1] if rec else "")):
                    for arm in "PBCD":
                        value = -f / 2 if arm in flags else f
                        row = (
                            sign(value) == sign(y),
                            bool(sign(value)),
                            abs(y - value),
                        )
                        for tag, use in (
                            ("all", True),
                            ("recent", i >= 105),
                            ("outside", outside),
                        ):
                            if use:
                                stats[group, j, arm, tag].append(row)
    assert not remaining
    for (group, j, arm, tag), rows in stats.items():
        section = documents[j]["audit" if tag == "outside" else "results"][group][tag]
        h, n, e = zip(*rows, strict=True)
        z = section["scores"][arm]
        assert (len(rows), sum(h), sum(n)) == (
            section["n"],
            z["hits"],
            z["directional_n"],
        )
        assert abs(fsum(e) / len(rows) - z["mae_pp"]) < 1e-10
    for group in GROUPS:
        for j, key in enumerate(("base", "rate")):
            verify_alert(alerts[group], risk["audit"][group]["alert"][key], j)
    return list(bins.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_risk_and_match():
    risk = load(LAST, SHA)

    def read(name):
        return load(name, risk["inputs"][name])

    match = read("city-resale-originmatch-20261216-v1.json")
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    records = {
        ix(r["observation_month"]): r
        for r in read("city-resale-pipeline-source-20261214-v1.json")["sources"]
    }
    path = paths(read, panel)
    series = tables(read)
    hist = []
    for d in (risk, match):
        assert d["verified_forecast_accuracy"] is None and not d["passed"]
        assert not any(
            v["windows"] for g in d["retrieval"].values() for v in g.values()
        )
    for stage in panel:
        docs = [d["publication_proxy"][stage] for d in (match, risk)]
        hist.extend(check(stage, panel, docs, series, path, records))
    levels = set().union(*hist)
    best = max(
        min(sum(x for p, x in b.items() if p >= q) for b in hist) for q in levels | {2}
    )
    assert risk["ceiling"] == {"levels": len(levels), "best_min_net": best}
