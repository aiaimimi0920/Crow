"""Do brief setbacks recover elsewhere? Decisions never read local future prices."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volhold import prepare
from .city_resale_volpresence import pressure, qualifies


def response(values):
    for i in (4, 3, 2):
        if values[i] < 1000 < min(values[i - 2 : i]):
            return i, values[i] * values[i + 1] > 1000**2, values[i + 1] > 1000
    return None


def ballot(cal, end, day, pools, city):
    months = [add_months(end, j) for j in range(-5, 1)]
    keys = set.union(*pools) - {city}
    if any(m not in cal or not keys <= cal[m][1].keys() for m in months):
        return None
    if any(str(cal[m][0]) > day for m in months):
        raise ValueError("late price in recovery signal")
    votes = []
    for group in pools:
        others = group - {city}
        series = {k: [cal[m][1][k] for m in months] for k in sorted(others)}
        copies = {
            k: v for k, ticks in series.items() if (v := response(ticks)) is not None
        }
        votes.append(
            {
                "eligible": len(others),
                "up": sum(v[-1] > 1000 for v in series.values()),
                "turns": copies,
                "n": len(copies),
                "recover": sum(v[1] for v in copies.values()),
                "bounce": sum(v[2] for v in copies.values()),
            }
        )
    return votes


def actions(votes):
    if votes is None:
        return ""
    n = sum(v["n"] for v in votes)
    return "".join(
        a
        for a, active in (
            ("P", all(v["n"] >= 3 and v["recover"] * 2 > v["n"] for v in votes)),
            ("B", n >= 6 and 2 * sum(v["recover"] for v in votes) > n),
            ("C", n >= 6 and 2 * sum(v["bounce"] for v in votes) > n),
            ("D", all(2 * v["up"] > v["eligible"] for v in votes)),
        )
        if active
    )


def decide(g, cal, turns):
    pools = [set(g["groups"][j]) for j in ("joint", "market16")]
    if list(map(len, pools)) != [52, 16] or pools[0] & pools[1]:
        raise ValueError("wrong pools")
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        for city in turns.get(t, {}):
            votes = ballot(cal, m, w["issued_on"], pools, city)
            lagged = ballot(cal, add_months(m, -1), w["issued_on"], pools, city)
            moves.setdefault(t, {})[city] = {
                "actions": actions(votes),
                "ballots": votes,
                "late": actions(lagged),
                "month": str(m)[:7],
            }
    return moves


def hindsight(cal, r):
    m = date.fromisoformat(r["month"] + "-01")
    stop = date.fromisoformat(r["origin"]).replace(day=1)
    if stop not in (add_months(m, 1), add_months(m, 2)):
        raise ValueError("wrong target gap")
    v = cal[m][1][r["city"]]
    days = [add_months(m, 1)]
    if stop != days[0]:
        days.append(stop)
    if any(str(cal[q][0]) <= r["issued"] for q in days):
        raise ValueError("gap price already released")
    gap = [cal[q][1][r["city"]] for q in days]
    return {
        "ticks": [v, *gap],
        "next_up": gap[0] > 1000,
        "gap_up": prod(gap) > 1000 ** len(gap),
        "reclaim": v < 1000 and v * gap[0] > 1000**2,
    }


def summarize(rows):
    return {
        "n": len(rows),
        "net": sum(r["net"] for r in rows),
        "adverse": sum(r["adverse"] for r in rows),
    }


def describe(rows, last):
    selected = [r for r in rows if "P" in r["actions"]]
    fresh = [r for r in selected if not r["prior"]]
    outside = [
        r
        for r in selected
        if r["city"] not in ("北京", "成都", "南昌")
        and r["origin"][:4] != "2019"
        and r["origin"] < last
    ]
    return {
        "audit": {a: pressure(rows, a, last) for a in "PBCD"},
        "late": summarize([r for r in rows if "P" in r["late"]]),
        "insufficient": summarize(
            [
                r
                for r in rows
                if not r["ballots"] or any(v["n"] < 3 for v in r["ballots"])
            ]
        ),
        "opposite": summarize(
            [
                r
                for r in rows
                if r["ballots"]
                and all(v["n"] >= 3 for v in r["ballots"])
                and "P" not in r["actions"]
            ]
        ),
        "fresh": summarize(fresh),
        "outside": summarize(outside),
        "hindsight_only": {
            key: summarize([r for r in rows if r["hindsight_only"][key]])
            for key in ("next_up", "gap_up", "reclaim")
        },
    }


def score(g, tape, cal, moves, parent):
    targets = labels(g["windows"], cal)
    entries = ledger(tape, moves, targets)
    out = {"checks": {"independent": False}}
    pooled = []
    for key in GROUPS:
        ref = parent[key]
        old = {(q["origin"], q["city"]): q for q in ref["ledger"]}
        rows = []
        for r in entries:
            if r["city"] not in g["groups"][key] or (
                key != "primary" and r["origin"] < tape[19][0]
            ):
                continue
            q = old.pop((r["origin"], r["city"]))
            if any(r[k] != q[k] for k in ("net", "adverse", "delta", "issued")):
                raise ValueError("changed first-down ledger")
            rows.append(
                dict(r, prior="P" in q["actions"], hindsight_only=hindsight(cal, r))
            )
        if old:
            raise ValueError("missing first-down events")
        pooled.extend(rows)
        z = out[key] = describe(rows, tape[-5][0])
        z["ledger"] = rows
        for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            result = z[tag] = evaluate(tape[i:], g["groups"][key], targets, subset)
            if any(result["scores"][a] != ref[tag]["scores"][a] for a in "JAR"):
                raise ValueError("changed benchmark")
        out["checks"][key] = qualifies(z, "P") and all(
            z[k]["net"] > 0 for k in ("late", "fresh", "outside")
        )
    out["pooled"] = describe(pooled, tape[-5][0])
    return out


def replay(panel, old, cal, parent):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    turns = prepare(tapes, {t: {} for t, _, _ in tapes["initial"]})
    moves = {s: decide(g, cal, turns[s]) for s, g in panel.items()}
    return {s: score(g, tapes[s], cal, moves[s], parent[s]) for s, g in panel.items()}
