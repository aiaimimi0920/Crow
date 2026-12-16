"""Learn bounded corrections from strictly matured out-of-group monthly losses."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

from . import city_resale_bandbreak as base
from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_resale_identity import histories
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP


def profile(a, values, city):
    side = direction(a)
    if not side or None in values:
        return None
    if len(values) != 3:
        raise ValueError("unexpected number of size bands")
    band = sum(abs(a) + 1e-12 >= x for x in (0.3, 1, 3))
    votes = [side * direction(v - 1000) for v in values]
    state = votes[0] if len(set(votes)) == 1 else 0
    return band, state, side * direction(city - 1000)


def keys(p):
    b, s, w = p
    return ("B", b, s), ("D", b), ("H", s), ("P", b, w)


def update(history, cells, ids, allowed):
    batch = defaultdict(list)
    for k, c in cells.items():
        if ids[k] not in allowed or c["profile"] is None:
            continue
        a = c["forecast_pct"]["A"]
        y = c["observed_pct"]
        loss = abs(a - y)
        gain = -direction(a) * c["observed_sign"]
        value = gain, abs(-a / 2 - y) - loss, abs(a / 2 - y) - loss
        for key in keys(c["profile"]):
            batch[key].append(value)
    for key, values in batch.items():
        acc = history.setdefault(key, [0, 0.0, 0.0, 0.0])
        acc[0] += 1
        for i, col in enumerate(zip(*values, strict=True), start=1):
            acc[i] += mean(col)


def action(totals, arm):
    n, gain, flip, half = totals
    if n < (12 if arm == "G" else 36):
        return 1
    eps = n * EPSILON_PP
    if arm != "C" and gain > eps and (arm == "L" or flip + eps < min(0, half)):
        return -0.5
    return 0.5 if half < -eps else 1


def decide(a, n, p, history):
    f = dict.fromkeys(base.ARMS, a)
    f["N"] = n
    if p is None:
        return f, None
    totals = {key[0]: history.get(key, (0, 0.0, 0.0, 0.0)) for key in keys(p)}
    for arm in "BCDGHLP":
        f[arm] = a * action(totals.get(arm, totals["B"]), arm)
    f["R"] = a / 2
    return f, list(totals["B"])


class Study:
    ARMS = base.ARMS
    PAIRS = base.PAIRS
    extra_checks = staticmethod(base.extra_checks)

    def __init__(self, parent):
        self.parent = parent

    def replay(self, windows, clock, book, ids, train):
        (stage, _, panels), (cal, bands) = book
        simple = windows is panels["current"]
        group = "market" + str(len(ids)) if simple else "joint"
        panel = self.parent[stage]["transfer" if simple else "results"][group]
        ledger = panel["all"]["audit"]["ledger"]
        schedule = [clock[w["origin"]] for w in windows]
        history = {g: {} for g in set(ids.values())}
        rows = []
        cursor = 0
        for w, (t, prices), info, limit in zip(
            windows, ledger, schedule, histories(schedule), strict=True
        ):
            if w["origin"] != t or prices.keys() != w["cities"].keys():
                raise ValueError("changed panel")
            while cursor < limit:
                for g, h in history.items():
                    update(h, rows[cursor]["cities"], ids, train - {g})
                cursor += 1
            m = date.fromisoformat(info["reference_month"] + "-01")
            if cal[m]["public_by_day"] > info["issued_on"]:
                raise ValueError("unpublished size record")
            cells = {}
            for k, c in w["cities"].items():
                n, a = prices[k]
                if n != c["forecast_pct"]["N"]:
                    raise ValueError("different original call")
                p = profile(a, bands[m][k], cal[m]["ticks"][k][0])
                f, stats = decide(a, n, p, history[ids[k]])
                cells[k] = {**project(c, f), "profile": p, "fit": stats}
            rows.append({"origin": t, "cities": cells})
        return rows

    @staticmethod
    def audit(rows):
        actions = Counter()
        events = []
        by = defaultdict(list)
        last = {ref: {} for ref in "AN"}
        spaced = {ref: Counter(n=0, net=0) for ref in last}
        for i, w in enumerate(rows):
            for k, c in w["cities"].items():
                p = c["forecast_sign"]
                f = c["forecast_pct"]
                by["right" if hit(c, "A") else "wrong"].append(c)
                if abs(f["B"]) > abs(f["A"]) or bool(p["A"]) != bool(p["B"]):
                    raise ValueError(
                        "calibration expanded a forecast or changed coverage"
                    )
                if c.get("fit") and c["fit"][0] >= 36:
                    actions["ready"] += 1
                if f["B"] != f["A"]:
                    kind = "shrink" if p["B"] == p["A"] else "flip"
                    actions[kind] += 1
                    by[kind].append(c)
                    events.append([w["origin"], k, kind, c["profile"], c["fit"]])
                for ref, counts in spaced.items():
                    if p[ref] != p["B"] and i - last[ref].get(k, -6) >= 6:
                        last[ref][k] = i
                        counts.update(n=1, net=p["B"] * c["observed_sign"])
        return {
            "actions": actions,
            "events": events,
            "spaced": spaced,
            "loss": {k: paired(v, "B", "A") for k, v in by.items()},
        }
