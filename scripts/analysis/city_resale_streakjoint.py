"""Same-target contrasts. Resample whole issue months for both editions together."""

from math import fsum
from random import Random

from .city_direction import direction
from .city_resale_flatfill import history

STAGES = ("initial", "revision")


def hold(first, last, j):
    if direction(first) * direction(last) < 0 and direction(first) == direction(j):
        return first, -last
    return last, last


def calls(g, old, stage, cal):
    tape = []
    for w in g["windows"]:
        history(cal, w, 2 if stage == "initial" else 1)
        t = w["origin"]
        entries = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            active = "B" in old["rows"].get(t, {}).get(k, {}).get("actions", "")
            entries[k] = {
                "R": -f["A"] / 2 if active else f["A"],
                "A": f["A"],
                "J": f["J"],
            }
        tape.append((t, w["issued_on"], entries))
    return tape


def align(initial, revision):
    events = []
    for (t, early, first), (u, late, last) in zip(initial, revision, strict=True):
        if t != u or early >= late or first.keys() != last.keys():
            raise ValueError("unavailable initial edition")
        for k, v in last.items():
            v["H"], v["M"] = hold(first[k]["R"], v["R"], v["J"])
            if v["H"] != v["R"]:
                events.append([t, k, v["H"], v["R"], v["J"]])
    return events


def paired(values, width, cities):
    n = len(values[0])
    if not 0 < width < n or any(len(v) != n for v in values):
        raise ValueError("misaligned month blocks")
    rng = Random(20261216)
    count, rem = divmod(n, width)
    series = [col for rows in values for col in zip(*rows, strict=True)]

    def chunks(seq, length, aggregate):
        return [aggregate((seq + seq)[i : i + length]) for i in range(n)]

    blocks = []
    for column, seq in enumerate(series):
        aggregate = fsum if column % 2 else sum
        blocks.append((chunks(seq, width, aggregate), chunks(seq, rem, aggregate)))
    draws = [[] for _ in range(len(values) + 1)]
    wins = 0
    for _ in range(4000):
        indices = [rng.randrange(n) for _ in range(count)]
        tail = rng.randrange(n) if rem else 0
        # Keep hit differences integral until after all blocks cancel.
        pairs = []
        for j in range(0, len(blocks), 2):
            full, rest = blocks[j]
            hits = sum(full[i] for i in indices) + rest[tail]
            loss, end = blocks[j + 1]
            delta = fsum([*(loss[i] for i in indices), end[tail]])
            pairs.append((100 * hits / (n * cities), delta / n))
        wins += int(all(x > 0 and y <= 0 for x, y in pairs))
        for bucket, value in zip(draws[:-1], pairs, strict=True):
            bucket.append(value)
        draws[-1].append(tuple(fsum(x) / len(values) for x in zip(*pairs, strict=True)))

    def interval(x):
        ordered = sorted(x)
        return [ordered[99], ordered[3899]]

    return {
        "joint": wins,
        "bands": [[interval(x) for x in zip(*v, strict=True)] for v in draws],
    }


def difference(v, y, new, base):
    a, b = v[new], v[base]
    s, t = direction(a), direction(b)
    truth = direction(y)
    return (
        int(s == truth) - int(t == truth),
        abs(a - y) - abs(b - y),
        int(bool(s)),
        int(bool(t)),
        truth,
    )


def summary(rows):
    return {
        "n": len(rows),
        "net": sum(r[0] for r in rows),
        "mae_change": fsum(r[1] for r in rows) / len(rows),
        "coverage": [sum(r[i] for r in rows) for i in (2, 3)],
        "by_truth": [sum(r[0] for r in rows if r[4] == j) for j in (-1, 0, 1)],
        "saved": sum(r[0] > 0 for r in rows),
        "lost": sum(r[0] < 0 for r in rows),
    }


def analyze(monthly):
    n = len(monthly[0])
    data = [r for batch in monthly for r in batch]
    stats = summary(data)
    gains = [sum(r[0] for r in batch) for batch in monthly]
    stats.update(
        recent=summary(data[-70 * n :]),
        phases=[sum(gains[j::6]) for j in range(6)],
        drop_city=stats["net"] - max(sum(r[0] for r in data[j::n]) for j in range(n)),
        drop_24=stats["net"]
        - max(sum(gains[j : j + 24]) for j in range(len(gains) - 23)),
    )
    return stats, [
        (g, fsum(r[1] for r in batch) / n)
        for g, batch in zip(gains, monthly, strict=True)
    ]


def compare(series, labels, keys, new, base):
    results = {}
    values = []
    gains = []
    for s, tape in series.items():
        monthly = [
            [difference(row[k], labels[t, k], new, base) for k in keys]
            for t, _, row in tape
        ]
        stats, v = analyze(monthly)
        results[s] = stats
        values.append(v)
        gains.append([r[0] for batch in monthly for r in batch])
    if len(gains) == 2:
        pairs = list(zip(*gains, strict=True))
        results["both"] = {
            "saved": pairs.count((1, 1)),
            "lost": pairs.count((-1, -1)),
            "opposite": sum(a * b < 0 for a, b in pairs),
        }
    results["blocks"] = {str(w): paired(values, w, len(keys)) for w in (12, 24)}
    results["stable"] = all(
        all(
            q["net"] > 0
            and q["mae_change"] <= 0
            and q["coverage"][0] >= q["coverage"][1]
            for q in (r, r["recent"])
        )
        and min(r["phases"]) > 0
        and all(
            z["bands"][i][0][0] > 0 and z["bands"][i][1][1] < 0
            for z in results["blocks"].values()
        )
        for i, r in enumerate(results[s] for s in series)
    )
    return results


def evaluate(panel, parent, cal):
    tapes = {s: calls(panel[s], parent[s], s, cal) for s in STAGES}
    events = align(tapes["initial"], tapes["revision"])
    groups = {}
    for group in ("primary", "other48", "market16"):
        keys = panel["initial"]["groups"][group]
        if keys != panel["revision"]["groups"][group]:
            raise ValueError("different membership")
        offset = 0 if group == "primary" else 19
        data = {s: tapes[s][offset:] for s in STAGES}
        targets = [
            {
                (w["origin"], k): w["cities"][k]["observed_pct"]
                for w in panel[s]["windows"][offset:]
                for k in keys
            }
            for s in STAGES
        ]
        if targets[0] != targets[1]:
            raise ValueError("different settlement")
        labels = targets[0]
        revision = {"revision": data["revision"]}
        results = groups[group] = {b: compare(data, labels, keys, "R", b) for b in "JA"}
        for s in STAGES:
            for tag in ("all", "recent"):
                score = parent[s]["results"][group][tag]["scores"]
                for b in "JA":
                    result = results[b][s]
                    r = result if tag == "all" else result[tag]
                    if (
                        score["B"]["hits"] - score[b]["hits"] != r["net"]
                        or abs(
                            score["B"]["mae_pp"] - score[b]["mae_pp"] - r["mae_change"]
                        )
                        > 1e-10
                    ):
                        raise ValueError("different candidate scores")
        results["H"] = compare(revision, labels, keys, "H", "R")
        results["magnitude"] = compare(revision, labels, keys, "H", "M")
    return groups, events
