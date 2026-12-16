"""Gate incremental reversals with strict same-edition mature evidence only."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import prod

from .city_resale_bullmix import dedup
from .city_resale_landentry import GROUPS, labels
from .city_resale_synthbase import score
from .city_resale_synthfold import passes
from .city_resale_synthgap import outside
from .city_resale_turnfern import periods, settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def evidence(history, city, donors):
    values = {}
    next_ok = ""
    spaced = 0
    blocks = Counter()
    for t, outcomes in sorted(history.items()):
        picked = [y for k, y in outcomes.items() if k != city and k in donors]
        if not picked:
            continue
        mean = Fraction(sum(picked), len(picked))
        values[t] = mean
        for j in range(6):
            blocks[month(t, -j)] += mean
        if t[:7] >= next_ok:
            spaced += 1
            next_ok = month(t, 6)
    net = sum(values.values(), Fraction())
    low = net - max([0, *blocks.values()])
    return {
        "n": len(values),
        "end": max(values, default=None),
        "spaced": spaced,
        "net": float(net),
        "low": float(low),
        "state": "short" if spaced < 3 else "unstable" if low <= 0 else "ready",
    }


def release(pending, history, cal, ref, issued):
    while pending:
        t = next(iter(pending))
        if month(t, 6) >= ref:
            break
        times = periods(t)
        if any(str(cal[m][0]) >= issued for m in times):
            raise ValueError("unavailable target price")
        history[t] = {}
        for k in pending.pop(t):
            v = prod(cal[m][1][k] for m in times)
            history[t][k] = int(v > 10**18) - int(v < 10**18)


def signals(previous, fold):
    rows = {}
    for name, panel in (("fixed", fold), ("candidate", previous)):
        for a in GROUPS:
            for p in panel[a]["ledger"]:
                if "P" not in p["actions"]:
                    continue
                j = p["origin"], p["city"]
                r = {
                    key: p[key]
                    for key in (
                        "origin",
                        "city",
                        "stage",
                        "issued",
                        "month",
                        "R",
                        "h",
                        "cap",
                        "value",
                    )
                }
                row = rows.setdefault(j, {**r, "fixed": False, "candidate": False})
                if any(v != row[k] for k, v in r.items()) or row[name]:
                    raise ValueError("mismatched overlays")
                row[name] = True
    return [rows[j] for j in sorted(rows)]


def decide(rows, groups, cal):
    full = set(groups["other48"])
    simple = set(groups["market16"])
    if (
        len(full) != 48
        or len(simple) != 16
        or full & simple
        or (full | simple) & set(groups["primary"])
    ):
        raise ValueError("invalid members")
    pending = defaultdict(list)
    history = {}
    for r in rows:
        if r["fixed"]:
            r.update(actions="PBCD", fit=None)
            continue
        t, k = r["origin"], r["city"]
        release(pending, history, cal, r["month"], r["issued"])
        pools = {"P": simple if k in simple else full, "C": full, "D": full | simple}
        fit = {a: evidence(history, k, pool) for a, pool in pools.items()}
        r.update(
            fit=fit,
            actions="".join(
                a for a in "PBCD" if a == "B" or fit[a]["state"] == "ready"
            ),
        )
        if k in full or k in simple:
            pending[t].append(k)


def assess(rows, seq, previous, fold):
    q = {"ledger": rows}
    for tag, test in (
        ("all", lambda r: True),
        ("recent", lambda r: r["origin"] >= seq[-70]["origin"]),
        ("late", lambda r: r["origin"] >= seq[-52]["origin"]),
        ("outside", lambda r: outside(r["origin"])),
        ("other", lambda r: r["city"] != "北京"),
    ):
        part = [r for r in rows if test(r)]
        base = previous[tag]
        last = seq[-5]["origin"]
        z = q[tag] = score(part, base, last)
        z["scores"].update(fold=fold[tag]["scores"]["P"], shock=base["scores"]["P"])
        extra = [r for r in part if not r["fixed"]]
        z["extra"] = {a: pressure(extra, a, last) for a in "PBCD"}
        z["overlap"] = sum(r["candidate"] and r["fixed"] for r in part)
        z["flow"] = {}
        for state in ("short", "unstable", "ready"):
            batch = [r for r in extra if r["fit"]["P"]["state"] == state]
            z["flow"][state] = [len(batch), sum(r["net"] for r in batch)]
        for arm in "PBCD":
            if (
                z["scores"][arm]["hits"]
                != z["scores"]["fold"]["hits"] + z["extra"][arm]["net"]
            ):
                raise ValueError("inconsistent incremental score")
    return q


def qualify(q, simple):
    if not simple and any(
        ("P" in r["actions"]) != ("C" in r["actions"]) for r in q["ledger"]
    ):
        raise ValueError("changed training pool")
    if not passes(q):
        return False
    for tag in ("all", "recent"):
        s = q[tag]["scores"]
        for a in ("B", "C", "fold", "shock"):
            if a == "C" and not simple:
                continue
            if (
                s["P"]["hits"] <= s[a]["hits"]
                or s["P"]["coverage"] < s[a]["coverage"]
                or s["P"]["mae"] > s[a]["mae"]
            ):
                return False
    x = q["all"]["extra"]["P"]
    return (
        min(
            x["drop_city"],
            x["drop_six"],
            x["early"],
            x["adverse"],
            q["increment"]["unique"][1],
            q["increment"]["spaced"][1],
            q["outside"]["extra"]["P"]["net"],
            q["other"]["extra"]["P"]["net"],
        )
        > 0
    )


def replay(panel, cal, previous, fold):
    out = {}
    for s, g in panel.items():
        rows = signals(previous[s], fold[s])
        clock = {w["origin"]: w for w in g["windows"]}
        for r in rows:
            w = clock[r["origin"]]
            if (
                r["stage"] != s
                or r["issued"] != w["issued_on"]
                or r["month"] != w["reference_month"][:7]
                or r["city"] not in w["cities"]
            ):
                raise ValueError("changed edition")
        decide(rows, g["groups"], cal)
        targets = labels(g["windows"], cal)
        settle(rows, targets, cal)
        for r in rows:
            y = targets[r["origin"], r["city"]][0]
            base = abs(y - r["cap"])
            r.update(delta=abs(y - r["value"]) - base, half=abs(y + r["value"]) - base)
        z = out[s] = {"checks": {"independent": False}}
        for a in GROUPS:
            part = [r for r in rows if r["city"] in g["groups"][a]]
            z[a] = assess(part, g["windows"], previous[s][a], fold[s][a])
    for a in GROUPS:
        all_rows = [r for z in out.values() for r in z[a]["ledger"]]
        pair = dedup(all_rows, "P")
        extra = dedup([r for r in all_rows if not r["fixed"]], "P")
        for z in out.values():
            q = z[a]
            q.update(paired=pair, increment=extra)
            z["checks"][a] = qualify(q, a == "market16")
    return out
