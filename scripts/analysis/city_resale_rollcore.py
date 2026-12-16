"""Assess rolling risks against zero and rate-only controls on identical forecasts."""

from collections import Counter, defaultdict, deque
from fractions import Fraction
from math import fsum, prod
from statistics import mean

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_fernfold import panels
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_rollpath import shrink, state
from .city_resale_streakjoint import calls
from .city_resale_turnfern import periods, settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def rates(x, fast, slow):
    d = x[0]
    if not fast[d] or not slow[d]:
        return None, "empty"
    _, b, c, e = shrink(slow[x], slow[d])
    base = Fraction(slow[d][1] + slow[d][3], slow[d].total())
    p = c + e
    direct = b + e
    if p == 0 or p == 1:
        return [direct, direct, base], "single"
    q = shrink(fast[x], fast[d])[2]
    return [direct + (q - p) * (e / p - b / (1 - p)), direct, base], "both"


def snapshot(batches):
    out = defaultdict(Counter)
    for batch in batches:
        for x, v in batch.values():
            out[x][v] += 1
            out[x[0]][v] += 1
    return out


def plan(tape, g, s, donors, keys, cal, fold):
    if set(donors) & set(keys):
        raise ValueError("overlapping cities")
    fast = deque(maxlen=12)
    slow = deque(maxlen=12)
    pending = {}
    previous = {}
    out = {}
    for i, (t, day, cells) in enumerate(tape[19:], 19):
        ms = history(cal, g["windows"][i], 2 if s == "initial" else 1)
        m = str(ms[-1])[:7]
        if i > 19:
            u, prior, _ = tape[i - 1]
            if month(t, -1) != u[:7] or day <= prior:
                raise ValueError("time order")
            z = {
                k: (x, 2 * int(x[0] * direction(cells[k]["R"]) < 0))
                for k, x in previous.items()
            }
            fast.append(z)
            pending[u] = z
        for u in list(pending):
            if month(u, 6) >= m:
                continue
            target = periods(u)
            if any(str(cal[j][0]) >= day for j in target):
                raise ValueError("settlement after cutoff")
            settled = {}
            for k, (x, v) in pending.pop(u).items():
                y = (prod(cal[j][1][k] for j in target) - 10**18) / 10**16
                settled[k] = x, v + int(x[0] * direction(y) < 0)
            slow.append(settled)
        prices = {k: [cal[j][1][k] for j in ms[-2:]] for k in cells}
        votes = Counter(direction(prices[k][-1] - 1000) for k in donors)
        previous = {}
        for k in donors:
            if direction(cells[k]["R"]):
                counts = votes - Counter([direction(prices[k][-1] - 1000)])
                previous[k] = state(k, cells[k], prices, counts, len(donors) - 1)
        if len(slow) < 12:
            continue
        if len(fast) != 12:
            raise ValueError("missing quick labels")
        fst, slw = snapshot(fast), snapshot(slow)
        for k in keys:
            f = cells[k]["R"]
            if not direction(f):
                continue
            x = state(k, cells[k], prices, votes, len(donors))
            scores, mode = rates(x, fst, slw)
            flags = "".join(
                a
                for a, p in zip("PBC", scores or [], strict=False)
                if p > Fraction(1, 2)
            )
            out[t, k] = {
                "origin": t,
                "city": k,
                "stage": s,
                "issued": day,
                "month": m,
                "pool": fold,
                "h": x[0],
                "R": f,
                "state": list(x),
                "mode": mode,
                "p": list(map(float, scores or [])),
                "actions": flags,
            }
    return out


def rank(rows, i):
    groups = defaultdict(list)
    for r in rows:
        groups[r["origin"], r["h"], r["pool"]].append((r["p"][i], r["net"] > 0))
    by_month = defaultdict(Counter)
    savings = []
    for (t, _, _), batch in groups.items():
        avg = mean(p for p, _ in batch)
        savings.extend((avg - y) ** 2 - (p - y) ** 2 for p, y in batch)
        pos = [p for p, y in batch if y]
        neg = [p for p, y in batch if not y]
        if pos and neg:
            by_month[t].update((p > q) - (p < q) for p in pos for q in neg)
    total = sum(by_month.values(), Counter())

    def auc(tab):
        return (tab[1] + tab[0] / 2) / tab.total()

    return {
        "pairs": total.total(),
        "wins": total[1],
        "ties": total[0],
        "months": len(by_month),
        "pair": auc(total) if total else None,
        "month": mean(map(auc, by_month.values())) if total else None,
        "reduction": fsum(savings),
    }


def diagnostics(rows):
    active = [r for r in rows if r["p"]]
    n = len(active)
    q = {
        "modes": dict(Counter(r["mode"] for r in rows)),
        "n": n,
        "zero": sum(r["net"] > 0 for r in active) / n if n else None,
    }
    for i, a in enumerate("PBCD"):
        keep = [r for r in active if a in r["actions"]]
        q[a] = {
            **rank(active, i),
            "mean": mean(r["p"][i] for r in active) if n else None,
            "brier": mean((r["p"][i] - (r["net"] > 0)) ** 2 for r in active)
            if n
            else None,
            "half": fsum(r["half"] for r in keep),
        }
    return q


def assess(seq, keys, targets, book, prior, cal):
    rows = []
    for a in prior["ledger"]:
        r = book.pop((a["origin"], a["city"]))
        if any(a[k] != r[k] for k in ("state", "issued", "month", "h", "R", "stage")):
            raise ValueError("changed prior state")
        if r["p"]:
            r["p"].append(a["p"][0])
            if "P" in a["actions"]:
                r["actions"] += "D"
        if r["actions"] and not direction(-r["R"] / 2):
            raise ValueError("lost direction")
        rows.append(r)
    settle(rows, targets, cal)
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = evaluate(seq[i:], keys, targets, part)
        for a in "JR":
            if v["scores"][a] != prior[tag]["scores"][a]:
                raise ValueError("unpaired baseline")
        if (
            not any(r["mode"] == "empty" for r in part)
            and v["scores"]["D"] != prior[tag]["scores"]["P"]
        ):
            raise ValueError("changed long history")
        v["previous"] = prior[tag]["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["study"] = diagnostics(part)
    return q


def qualifies(q):
    if not passes(q):
        return False
    for tag in ("all", "recent"):
        v = q[tag]
        a = v["scores"]["P"]
        for j in "BCD":
            b = v["scores"][j]
            if (
                a["hits"] <= b["hits"]
                or a["mae"] > b["mae"]
                or a["coverage"] < b["coverage"]
            ):
                return False
        z = v["study"]
        p = z["P"]
        if (
            not p["pairs"]
            or min(p["pair"], p["month"]) <= 0.5
            or p["reduction"] <= 0
            or p["brier"] >= min(z["zero"], z["C"]["brier"], z["D"]["brier"])
        ):
            return False
    return True


def replay(panel, old, cal, previous):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        groups = g["groups"]
        full = sorted(groups["other48"])
        book = plan(
            tape, g, s, full, groups["primary"] + groups["market16"], cal, "full"
        )
        for name, keys in panels(groups).items():
            if name != "simple":
                book.update(
                    plan(tape, g, s, sorted(set(full) - set(keys)), keys, cal, name)
                )
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            z[group] = assess(
                seq, groups[group], targets, book, previous[s][group], cal
            )
    for group in GROUPS:
        pair = dedup([r for z in out.values() for r in z[group]["ledger"]], "P")
        for z in out.values():
            z[group]["paired"] = pair
            z["checks"][group] = qualifies(z[group])
    return out
