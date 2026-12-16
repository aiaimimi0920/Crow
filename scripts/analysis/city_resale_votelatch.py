"""Expiry at loss of a counter-majority, on monthly or actual signature clocks."""

from collections import Counter

from .city_resale_bankyear import outcomes
from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def board(g, v, i):
    w = g["windows"][i]
    b = v["windows"][i]
    keys = g["groups"]["joint"]
    if any(w[k] != b[k] for k in CLOCK) or set(keys) != set(v["groups"]["joint"]):
        raise ValueError("unmatched electorate")
    full = {k for k in keys if b["cities"][k]["forecast_sign"]["L"] < 0}
    simple = {k for k in keys if b["cities"][k]["forecast_sign"]["T"] > 0}
    polls = {}
    for k, c in w["cities"].items():
        n = len(keys) - int(k in keys)
        row = b["cities"][k]
        x = len(full) - int(k in full)
        y = len(simple) - int(k in simple)
        if (
            (2 * x > n) != (row["full_vote"] < 0)
            or (2 * y > n) != (row["simple_vote"] > 0)
            or row["forecast_sign"]["L"] != c["forecast_sign"]["L"]
        ):
            raise ValueError("different majority")
        polls[k] = (n, x, y, row["simple_vote"])
    return {
        "month": w["reference_month"],
        "issued": w["issued_on"],
        "simple": simple,
        "polls": polls,
    }


def split(v, margin=0):
    n, f, s, _ = v
    return 2 * min(f, s) > n + 2 * margin


def closed(v, margin=0):
    n, f, s, _ = v
    return 2 * f > n + 2 * margin and 2 * s <= n - 2 * margin


def distinct(history, k, margin):
    # A same-price second signature supersedes the earlier one in the history.
    seen = set()
    dates = []
    for b in reversed(history):
        if b["month"] in seen:
            continue
        if not split(b["polls"][k], margin):
            return []
        seen.add(b["month"])
        dates.append(b["issued"])
        if len(dates) == 2:
            return dates[::-1]
    return []


def shift(a, b, k):
    before = a["simple"] - {k}
    after = b["simple"] - {k}
    return [len(before - after), len(after - before)]


def replay(panel, cal, votes, margin):
    stages = ("initial", "revision")
    tapes = {s: [] for s in stages}
    boards = {s: [] for s in stages}
    timeline = []
    carried = {}
    for i in range(len(panel["initial"]["windows"])):
        for s in stages:
            g = panel[s]
            w = g["windows"][i]
            end = history(cal, w, 2 if s == "initial" else 1)[-1]
            rows = {}
            if i >= 19:
                if i > 19 and s == "initial":
                    match(w, panel["revision"]["windows"][i - 1])
                now = board(g, votes[s], i)
                if timeline and timeline[-1]["issued"] >= now["issued"]:
                    raise ValueError("out of order")
                prior = boards[s]
                new = {}
                for k, v in now["polls"].items():
                    if not closed(v, margin):
                        continue
                    starts = distinct(timeline, k, margin)
                    if (
                        timeline
                        and timeline[-1]["month"] == now["month"]
                        and k in carried
                    ):
                        starts = carried[k]
                    if starts:
                        new[k] = starts
                    c = w["cities"][k]["forecast_sign"]
                    if min(c["L"], c["A"]) <= 0 or cal[end][1][k] < 1000:
                        continue
                    one = bool(prior and split(prior[-1]["polls"][k], margin))
                    twice = (
                        one and len(prior) >= 2 and split(prior[-2]["polls"][k], margin)
                    )
                    if not one and not starts:
                        continue
                    local = twice and all(
                        a["forecast_sign"]["L"] > 0 > a["forecast_sign"]["A"]
                        for a in [p["cities"][k] for p in g["windows"][i - 2 : i]]
                    )
                    flags = (
                        ("P" if twice else "")
                        + ("B" if local else "")
                        + ("C" if one else "")
                        + ("D" if starts else "")
                    )
                    rows[k] = {
                        "actions": flags,
                        "board": list(v),
                        "early": starts,
                        "prior": [list(b["polls"][k]) for b in prior[-2:]],
                        "shift": shift(prior[-1], now, k) if prior else None,
                        "same": shift(timeline[-1], now, k)
                        if s == "initial" and i > 19
                        else None,
                    }
                carried = new
                timeline.append(now)
                prior.append(now)
            tapes[s].append(
                {
                    **{x: w[x] for x in CLOCK},
                    "rows": rows,
                    "cities": {
                        k: apply(c, rows.get(k)) for k, c in w["cities"].items()
                    },
                }
            )
    return tapes


def summarize(z):
    for tag, q in z["signal"].items():
        ledger = z["audit"][tag]["ledger"]
        for a in "PBCD":
            used = [r for r in ledger if a in r["actions"]]
            by_month = Counter()
            for r in used:
                by_month[r["origin"]] += r["net"]
            q[a] = {
                "zero": outcomes([r for r in used if not r["board"][-1]]),
                "negative": outcomes([r for r in used if r["board"][-1] < 0]),
                "outside": outcomes([r for r in used if r["origin"][:4] != "2021"]),
                "by_month": dict(by_month),
                "drop_month": sum(by_month.values()) - max([0, *by_month.values()]),
            }
