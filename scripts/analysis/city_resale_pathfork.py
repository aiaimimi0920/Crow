"""Select possible diverging pairs before looking at either future direction."""

from collections import Counter
from datetime import date
from itertools import combinations

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

GROUPS = ("primary", "other48", "market16")
FOUND = {"2016-12", "2017-07", "2019-03", "2019-04", "2020-11", "2022-05"}
ORIGINS = (
    "2017-02",
    "2017-09",
    "2019-05",
    "2019-06",
    "2021-01",
    "2022-07",
    "2019-04",
    "2020-12",
    "2022-06",
)


def target(origin):
    first = date.fromisoformat(origin[:7] + "-01")
    return {add_months(first, j) for j in range(1, 7)}


def signal(r, tick):
    now = r["now"]
    h = direction(r["a"])
    return {
        "a": r["a"],
        "P": h * round(now["raw"] - now["e"], 10),
        "B": h * now["raw"],
        "C": h * (tick - 1000),
        "D": h * r["prior"]["raw"],
    }


def match(data):
    peers = {k: [] for k in data}
    pairs = []
    for i, j in combinations(data, 2):
        a, b = data[i]["a"], data[j]["a"]
        if a * b > 0 and round(abs(a - b), 10) <= 0.1:
            peers[i].append(j)
            peers[j].append(i)
            pairs.append((i, j))
    moves = {}
    for k, opponents in peers.items():
        if not opponents:
            continue
        flags = "".join(
            a
            for a in "PBCD"
            if data[k][a] < 0
            and 2 * sum(data[j][a] > 0 for j in opponents) > len(opponents)
        )
        moves[k] = {"actions": flags, "peers": sorted(opponents)}
    return moves, pairs


def replay(g, parent, cal, lag):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        rows = parent.get(w["origin"], {})
        data = {k: signal(r, cal[m][1][k]) for k, r in rows.items()}
        moves = {}
        pairs = {}
        for tag in GROUPS:
            batch = {k: data[k] for k in g["groups"][tag] if k in data}
            picked, pairs[tag] = match(batch)
            if moves.keys() & picked.keys():
                raise ValueError("overlapping groups")
            moves.update(picked)
        cells = {}
        for k, c in w["cities"].items():
            info = moves.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append(
            {
                **{q: w[q] for q in CLOCK},
                "cities": cells,
                "moves": moves,
                "pairs": pairs,
                "data": data,
            }
        )
    return tape


def audit(tape, tag):
    counts = Counter()
    choices = {a: Counter() for a in "PBCD"}
    discovery = set().union(*(target(t) for t in ORIGINS))
    for w in tape:
        rows = w["data"]
        cells = w["cities"]
        net = {
            k: -direction(r["a"]) * cells[k]["observed_sign"] for k, r in rows.items()
        }
        for i, j in w["pairs"][tag]:
            x, y = net[i], net[j]
            name = (
                "flat"
                if not x * y
                else "split"
                if x != y
                else "both_wrong"
                if x == 1
                else "both_right"
            )
            counts[name] += 1
            for arm, c in choices.items():
                a, b = rows[i][arm], rows[j][arm]
                if a != b:
                    gain = x if a < b else y
                    c["picked"] += 1
                    c["net"] += gain
                    c["won"] += int(name == "split" and gain > 0)
                elif name == "split":
                    c["tied"] += 1
        members = {k for pair in w["pairs"][tag] for k in pair}
        counts["matched"] += len(members)
        clean = w["reference_month"] not in FOUND
        outside = discovery.isdisjoint(target(w["origin"]))
        for k in members:
            for a in w["moves"][k]["actions"]:
                c = choices[a]
                c["no_beijing"] += int(k != "北京") * net[k]
                for keep, key in ((clean, "new_table"), (outside, "disjoint")):
                    if keep:
                        c[key + "_n"] += 1
                        c[key + "_net"] += net[k]
    return {"counts": dict(counts), "arms": {a: dict(v) for a, v in choices.items()}}


def overlap(first, second, tag):
    def events(tape, arm):
        return {
            (w["reference_month"], k)
            for w in tape
            for pair in w["pairs"][tag]
            for k in pair
            if arm in w["moves"][k]["actions"]
        }

    return {a: len(events(first, a) & events(second, a)) for a in "PBCD"}
