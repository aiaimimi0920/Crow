"""A signed alert may last until the first price in its target becomes public."""

from collections import Counter, deque
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def alarms(signs, local):
    h = signs["A"]
    return {
        **{a: h if h * signs[b] < 0 else 0 for a, b in zip("PBC", "JLN", strict=True)},
        "D": int(local),
    }


def remaining(events, current, end, h, need):
    if current or not h:
        return None
    for step, (month, vote) in enumerate(events, 1):
        if add_months(month, 1) <= end:
            break
        if not vote:
            continue
        if vote == h:
            break
        if need == 1 or (
            step < len(events) and events[step] == (add_months(month, -1), vote)
        ):
            return [str(month)[:7], step, vote]
        break
    return None


def replay(g, cal, stage, local, need):
    tape = []
    counts = Counter()
    trail = deque(maxlen=3)
    for i, w in enumerate(g["windows"]):
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        if i >= 19:
            m = date.fromisoformat(w["origin"]).replace(day=1)
            if trail and add_months(trail[0][0], 1) != m:
                raise ValueError("monthly tape gap")
            prior = local.get(w["origin"], {})
            signals = {}
            for k, c in w["cities"].items():
                signs = c["forecast_sign"]
                now = alarms(signs, "P" in prior.get(k, {}).get("actions", ""))
                signals[k] = now
                details = {}
                for a, v in now.items():
                    events = [(q, p[k][a]) for q, p in trail]
                    if v and (need == 1 or (events and events[0][1] == v)):
                        counts[a] += 1
                    keep = remaining(events, v, end, signs["A"], need)
                    if keep:
                        details[a] = keep
                if details:
                    rows[k] = {
                        "actions": "".join(details),
                        "starts": details,
                        "tick": cal[end][1][k],
                    }
            trail.appendleft((m, signals))
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, dict(counts)


def summarize(z):
    for tag, q in z["signal"].items():
        ledger = z["audit"][tag]["ledger"]
        for a in "PBCD":
            rows = [r for r in ledger if a in r["actions"]]
            first = {(r["city"], r["starts"][a][0]): r for r in reversed(rows)}
            info = q[a] = {"first": outcomes(list(first.values()))}
            for step in (1, 2):
                at = [r for r in rows if r["starts"][a][1] == step]
                info[str(step)] = {"all": outcomes(at)}
                for key, sign in (("for", 1), ("against", -1), ("flat", 0)):
                    group = []
                    for r in at:
                        v = (r["tick"] - 1000) * r["starts"][a][2]
                        if int(v > 0) - int(v < 0) == sign:
                            group.append(r)
                    info[str(step)][key] = outcomes(group)
