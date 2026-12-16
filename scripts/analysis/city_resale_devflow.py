"""Compare volume and close-location signals with day counts, at the original calls."""

from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from statistics import mean, median

from .city_resale_bearpath import count
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_devquote import assess
from .city_resale_landentry import GROUPS, labels, ledger
from .city_resale_streakjoint import calls


def stock(dates, quotes, bars):
    weighted = equal = change = total = 0
    for d in dates:
        o, c = quotes[d]
        h, l, v = bars[d]
        if not l <= min(o, c) <= max(o, c) <= h or v <= 0:
            raise ValueError("invalid range or volume")
        pos = Fraction(2 * c - h - l, h - l) if h > l else Fraction()
        total += v
        weighted += pos * v
        equal += pos
        change += v * ((c > o) - (c < o))
    return [weighted / total, equal / len(dates), Fraction(change, total)]


def compare(values, k):
    peers = [v for j, v in values.items() if j != k]
    if len(peers) < 4:
        raise ValueError("missing peers")
    return [v > 0 and v > median(p[i] for p in peers) for i, v in enumerate(values[k])]


def board(q, quotes, bars):
    dates = q["sessions"]
    start, end = q["interval"]
    if not dates or not start <= dates[0] <= dates[-1] < end:
        raise ValueError("outside interval")
    groups = defaultdict(list)
    for code, data in quotes.items():
        k = data["candidate"]
        if data["eligible"] and k in q["votes"]:
            groups[k].append(stock(dates, data["cents"], bars[code]))
    if groups.keys() != q["votes"].keys():
        raise ValueError("different coverage")
    return {
        k: [median(col) for col in zip(*rows, strict=True)]
        for k, rows in groups.items()
    }


def prepare(tape, original, quotes, bars):
    events = defaultdict(dict)
    for group in GROUPS:
        for r in original[group]["ledger"]:
            events[r["origin"]][r["city"]] = r
    boards = {}
    moves = {}
    for i in range(20, len(tape)):
        t, day, cells = tape[i]
        q = original["quotes"][t]
        if q["interval"] != [tape[i - 1][1], day]:
            raise ValueError("different clock")
        b = boards[t] = board(q, quotes, bars)
        rows = moves[t] = {}
        for k, r in events[t].items():
            if (
                cells[k]["R"] != r["forecast"]
                or r["issued"] != day
                or (k in b) != (r["score"] is not None)
            ):
                raise ValueError("different quote or call")
            choices = compare(b, k) if k in b else [False] * 3
            flags = "".join(
                a for a, v in zip("PBC", choices, strict=True) if v and r["weak"]
            )
            rows[k] = {j: r[j] for j in ("stage", "month", "weak", "forecast")}
            rows[k].update(
                score=[float(x) for x in b[k]] if k in b else None,
                prior="P" in r["actions"],
                actions=flags + ("D" if choices[0] else ""),
            )
    return moves, boards


def summarize(data):
    if not data:
        return {"months": 0}
    vals = [v for _, _, v in data]
    gaps = [(t, a - b) for t, _, (a, b, *_) in data]
    outside = [
        mean(x for t, x in gaps if t[:4] != year)
        for year in {t[:4] for t, x in gaps}
        if any(t[:4] != year for t, x in gaps)
    ]
    return {
        "months": len(data),
        "pairs": sum(n for _, n, _ in data),
        "accuracy": [mean(col) for col in zip(*vals, strict=True)],
        "min_gap": min(outside, default=None),
        "monthly": data,
    }


def ranking(tape, boards, gap, targets):
    rows = defaultdict(dict)
    for group in GROUPS:
        for r in gap[group]["repeat"]["ledger"]:
            if r["peer"] is not None:
                rows[r["origin"]][r["city"]] = r["quarter"]
    samples = defaultdict(list)
    for t, _, cells in tape:
        data = rows[t]
        features = {k: [*boards[t][k][:2], v, cells[k]["R"]] for k, v in data.items()}
        pairs = defaultdict(list)
        for a, b in combinations(features, 2):
            x = targets[t, a][0]
            y = targets[t, b][0]
            if x * y >= 0:
                continue
            i, j = (a, b) if x > 0 else (b, a)
            scores = [
                1 if u > v else 0 if u < v else 0.5
                for u, v in zip(features[i], features[j], strict=True)
            ]
            pairs["all"].append(scores)
            if "北京" not in (a, b):
                pairs["other"].append(scores)
        for key, v in pairs.items():
            samples[key].append(
                [t, len(v), [mean(col) for col in zip(*v, strict=True)]]
            )
    return {k: summarize(samples[k]) for k in ("all", "other")}


def replay(panel, old, cal, parent, original, quotes, bars):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves, boards = prepare(tape, original[s], quotes, bars)
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {
            "checks": {"independent": False},
            "ranking": ranking(tape, boards, parent[s], targets),
        }
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            subset = [r for r in rows if r["city"] in keys]
            prior = original[s][group]
            q = z[group] = assess(seq, keys, targets, subset, prior)
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                part = [r for r in subset if r["origin"] >= seq[i][0]]
                q[tag]["daily"] = prior[tag]["scores"]["P"]
                q[tag]["overlap"] = {
                    key: count(
                        [
                            r
                            for r in part
                            if r["prior"] == a and ("P" in r["actions"]) == b
                        ]
                    )
                    for key, a, b in (
                        ("both", True, True),
                        ("old", True, False),
                        ("new", False, True),
                    )
                }
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["other"] = {a: dedup(rows, a) for a in "BCD"}
            z["checks"][group] = passes(q) and all(
                q[tag]["scores"]["P"]["hits"]
                > max(
                    q[tag]["daily"]["hits"],
                    *(q[tag]["scores"][a]["hits"] for a in "BC"),
                )
                for tag in ("all", "recent")
            )
    return out
