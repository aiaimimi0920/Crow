"""Local developer intraday performance in the interval between consecutive same-edition calls."""

from bisect import bisect_left
from collections import defaultdict
from fractions import Fraction
from statistics import median

from .city_direction import direction
from .city_resale_bearpath import count
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def prices(facts):
    stocks = defaultdict(list)
    for v in facts["companies"].values():
        if v["eligible"]:
            stocks[v["candidate"]].append(
                {d: Fraction(c, o) for d, (o, c) in v["cents"].items()}
            )
    return stocks


def city_returns(stocks, dates):
    return {
        k: [median(q[d] for q in series) for d in dates]
        for k, series in stocks.items()
        if all(q.keys() >= set(dates) for q in series)
    }


def votes(days, stocks, before, at):
    if not days[0] <= before < at <= days[-1]:
        raise ValueError("invalid session interval")
    window = days[bisect_left(days, before) : bisect_left(days, at)]
    data = city_returns(stocks, window)
    out = {}
    if len(window) >= 10 and len(data) >= 5:
        for k, rates in data.items():
            peers = [v for j, v in data.items() if j != k]
            own = relative = 0
            for i, r in enumerate(rates):
                b = median(p[i] for p in peers)
                own += (r > 1) - (r < 1)
                relative += (r > b) - (r < b)
            out[k] = [own, relative]
    return {
        "interval": [before, at],
        "sessions": window,
        "complete": sorted(data),
        "votes": out,
    }


def actions(weak, score):
    if not score:
        return ""
    own, peer = score
    return (
        ("P" if weak and min(score) > 0 else "")
        + ("B" if weak and peer > 0 else "")
        + ("C" if weak and own > 0 else "")
        + ("D" if min(score) > 0 else "")
    )


def prepare(tape, g, s, days, stocks, previous):
    first = {
        (r["origin"], r["city"])
        for group in GROUPS
        for name in ("long", "short")
        for r in previous[group][name]["ledger"]
    }
    pools = [set(g["groups"][a]) for a in ("joint", "market16")]
    moves = {}
    book = {}
    for i in range(20, len(tape)):
        u, before, old = tape[i - 1]
        t, issued, now = tape[i]
        if (
            month(t, -1) != u[:7]
            or old.keys() != now.keys()
            or now.keys() != set.union(*pools)
        ):
            raise ValueError("unpaired panels")
        q = book[t] = votes(days, stocks, before, issued)
        rows = moves[t] = {}
        down = {k for k in now if direction(now[k]["R"]) < 0}
        for k in sorted(down):
            if direction(old[k]["R"]) != 1:
                continue
            first.remove((t, k))
            counts = [[len((pool - {k}) & down), len(pool - {k})] for pool in pools]
            weak = all(2 * a > n for a, n in counts)
            score = q["votes"].get(k)
            rows[k] = {
                "month": g["windows"][i]["reference_month"],
                "stage": s,
                "weak": weak,
                "counts": counts,
                "score": score,
                "actions": actions(weak, score),
                "forecast": now[k]["R"],
            }
    if first:
        raise ValueError("missing first declines")
    return moves, book


def assess(seq, keys, targets, rows, baseline):
    out = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        batch = seq[i:]
        part = [r for r in rows if r["origin"] >= batch[0][0]]
        v = out[tag] = evaluate(batch, keys, targets, part)
        prior = baseline[tag]
        if any(v["scores"][a] != prior["scores"][a] for a in "JAR"):
            raise ValueError("different comparison")
        v["previous"] = prior["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["flow"] = {
            name: count(data)
            for name, data in (
                ("all", part),
                ("weak", [r for r in part if r["weak"]]),
                ("quoted", [r for r in part if r["score"]]),
                ("both", [r for r in part if r["weak"] and r["score"]]),
            )
        }
    return out


def replay(panel, old, cal, parent, days, facts, previous):
    stocks = prices(facts)
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        moves, book = prepare(tape, g, s, days, stocks, previous[s])
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[s] = {"checks": {"independent": False}, "quotes": book}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            z[group] = assess(
                seq,
                keys,
                targets,
                [r for r in rows if r["city"] in keys],
                parent[s][group],
            )
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["other"] = {a: dedup(rows, a) for a in "BCD"}
            z["checks"][group] = passes(q)
    return out
