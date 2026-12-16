"""Local expansion before the first bearish issue, with a fixed pre-twelfth tape."""

from collections import defaultdict
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_monthly import select
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize
from .city_resale_whmix import month

KNOWN = ("2020-12", "2021-01", "2022-01", "2026-01", "2026-02")


def daily(t, pair):
    a, b = pair
    if not a or not b:
        return None
    d = date.fromisoformat(t).replace(day=1)
    first, prev = add_months(d, -1), add_months(d, -2)
    return min(a) * (first - prev).days > max(b) * (d - first).days


def volumes(district, bj, sz, weekly, monthly):
    source = {}
    for w in sz:
        t = w["origin"]
        if t != w["issued_on"]:
            raise ValueError("not initial")
        votes = defaultdict(dict)
        for k, r in district[t].items():
            if r["source"] == "used":
                votes[k]["district"] = r["up"]
        pair = daily(t, bj[t]["units"])
        if pair is not None:
            votes["北京"]["registration"] = pair
        if "深圳" in w["cities"]:
            rows = w["cities"]["深圳"]["volume"]["volumes"][:2]
            if all(rows):
                for i, r in enumerate(rows, 1):
                    if r["last"] >= t or r["month"] != month(t, -i):
                        raise ValueError("wrong contract month")
                votes["深圳"]["contract"] = daily(
                    t, [[r["low"], r["high"]] for r in rows]
                )
        for k, (area, _, level, mom, _) in (
            weekly.get(t[:7], {}).get("rows", {}).items()
        ):
            if area > 0 and level > 0 and mom is not None:
                votes[k]["weekly"] = mom > 0
        for k, r in select(monthly, t, t, 2).items():
            votes[k]["monthly"] = r["mom"] > 0
        source[t] = dict(votes)
    return source


def classify(j, votes):
    expand = bool(votes) and all(votes.values())
    return (
        ("P" if j and expand else "")
        + ("B" if j else "")
        + ("C" if j and votes and not expand else "")
        + ("D" if expand else "")
    )


def prepare(tapes, source):
    out = {s: {} for s in tapes}
    recent = []
    for a, b in zip(tapes["initial"], tapes["revision"], strict=True):
        if a[0] != b[0] or a[1] >= b[1] or a[1] != a[0] or a[2].keys() != b[2].keys():
            raise ValueError("mismatched issues")
        for stage, (t, day, cells) in (("initial", a), ("revision", b)):
            if recent and recent[-1][0] >= day:
                raise ValueError("out of order")
            if len(recent) >= 2:
                for k, r in cells.items():
                    if direction(r["R"]) != -1 or not all(
                        k in v and direction(v[k]["R"]) == 1 for _, v in recent
                    ):
                        continue
                    if direction(-r["R"] / 2) != 1:
                        raise ValueError("lost coverage")
                    out[stage].setdefault(t, {})[k] = {
                        "j": direction(r["J"]),
                        "votes": source[t].get(k, {}),
                    }
            recent = [*recent[-1:], (day, cells)]
    return out


def matched(rows):
    by_month = defaultdict(list)
    for r in rows:
        if "B" in r["actions"] and r["votes"]:
            by_month[r["origin"]].append(r)
    options = []
    for t, batch in by_month.items():
        n = sum("P" in r["actions"] for r in batch)
        options.append(
            [t, n, len(batch), n * sum(r["net"] for r in batch) / len(batch)]
        )
    return {
        "months": options,
        "switchable": sum(0 < n < size for _, n, size, _ in options),
        "expected": fsum(r[-1] for r in options),
    }


def assess(seq, names, targets, rows, baseline):
    z = {
        "ledger": rows,
        "audit": {a: summarize(rows, a) for a in "PBCD"},
        "matched": matched(rows),
    }
    for tag, i in (("all", 0), ("recent", -70)):
        z[tag] = evaluate(
            seq[i:], names, targets, [r for r in rows if r["origin"] >= seq[i][0]]
        )
        for a in "JAR":
            if z[tag]["scores"][a] != baseline[tag]["scores"][a]:
                raise ValueError("different comparison")
    z["missing"] = summarize([r for r in rows if not r["votes"]], "B")
    z["unseen_city"] = summarize(
        [r for r in rows if r["city"] not in ("武汉", "广州")], "P"
    )
    z["outside"] = summarize(
        [
            r
            for r in rows
            if not any(
                month(r["origin"], -5) <= m <= month(r["origin"], 5) for m in KNOWN
            )
        ],
        "P",
    )
    return z


def study(g, tape, cal, moves, parent):
    targets = labels(g["windows"], cal)
    result = {"checks": {"independent": False}}
    for mode in ("all", "units", "area"):
        scoped = {}
        for t, entries in moves.items():
            scoped[t] = {}
            for k, q in entries.items():
                votes = {
                    a: v
                    for a, v in q["votes"].items()
                    if mode == "all" or (mode == "area") == (a in ("monthly", "weekly"))
                }
                scoped[t][k] = {
                    "votes": votes,
                    "j": q["j"],
                    "actions": classify(q["j"] > 0, votes),
                }
        rows = ledger(tape, scoped, targets)
        result[mode] = {}
        for key in GROUPS:
            names = g["groups"][key]
            seq = tape if key == "primary" else tape[19:]
            subset = [
                r for r in rows if r["city"] in names and r["origin"] >= seq[0][0]
            ]
            result[mode][key] = assess(
                seq, names, targets, subset, parent["0"]["groups"][key]
            )
    for key in GROUPS:
        main = result["all"][key]
        p = main["audit"]["P"]
        good = (
            min(
                p["adverse"],
                p["drop_year"],
                p["spaced"],
                main["unseen_city"]["net"],
                main["outside"]["net"],
            )
            > 0
        )
        for tag in ("all", "recent"):
            s = main[tag]["scores"]
            for a in "JR":
                good &= (
                    s["P"]["hits"] > s[a]["hits"]
                    and s["P"]["mae"] <= s[a]["mae"]
                    and s["P"]["coverage"] >= s[a]["coverage"]
                )
        result["checks"][key] = good
    return result


def replay(panel, old, cal, source, parent):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    turns = prepare(tapes, source)
    return {s: study(g, tapes[s], cal, turns[s], parent[s]) for s, g in panel.items()}
