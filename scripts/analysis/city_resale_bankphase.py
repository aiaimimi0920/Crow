"""Disentangle same-count analogues from recency coverage and trajectory matching."""

from collections import Counter
from datetime import date
from statistics import mean

from . import city_resale_bankfree as base
from .city_resale_bankjudge import learn
from .city_resale_origintrace import apply
from .city_resale_pathrisk import ready
from .city_resale_votetwin import CLOCK


def select(history, counts, now, arm):
    phase = arm in "PC"
    balanced = arm in "PB"
    dims = 2 if phase else 1
    if len(history) != 36 or len(now) < dims:
        raise ValueError("invalid timeline")
    selected = []
    width = 12 if balanced else 36
    for start in range(0, 36, width):
        group = [
            t
            for t in reversed(history[start : start + width])
            if len(counts[t]) >= dims and counts[t][0] >= 2
        ]
        if len(group) < width // 3:
            return [], "short"

        def distance(t):
            return sum(abs(counts[t][j] - now[j]) for j in range(dims))

        selected.extend(sorted(group, key=distance)[: width // 3])
    for j in range(dims):
        values = [counts[t][j] for t in selected]
        if not min(values) <= now[j] <= max(values):
            return selected, ("now", "lag")[j]
    return selected, "ok"


def replay(g, cal, lag, prior):
    old, eligible = base.replay(g, cal, lag)
    donors = sorted(set(g["groups"]["donors"]) - {"兰州"})
    counts = {h: {} for h in (-1, 1)}
    by = {}
    cache = {}
    tape = []
    for i, (w, source) in enumerate(zip(g["windows"], old, strict=True)):
        t = w["origin"]
        by[t] = source
        if i >= 19:
            for h, series in counts.items():
                series[t] = tuple(
                    sum(old[j]["calls"][k] == h for k in donors)
                    for j in (i, i - 3)
                    if j >= 19
                )
        plans = {}
        rows = {}
        if source["full"]:
            at = date.fromisoformat(w["issued_on"])
            m = date.fromisoformat(w["reference_month"] + "-01")
            history = [u for u in counts[1] if ready(by[u], m, at, cal)][-36:]
            for h in (-1, 1):
                peers = [
                    source["features"][k][0] for k in donors if source["calls"][k] == h
                ]
                if len(peers) < 2:
                    continue
                group = plans[str(h)] = {}
                for arm in "PBCD":
                    ids, status = select(history, counts[h], counts[h][t], arm)
                    plan = group[arm] = {"selected": ids, "status": status}
                    if status == "ok":
                        for u in ids:
                            if (u, h) not in cache:
                                cache[u, h] = learn(by[u], donors, h, cal, m, at)
                        plan["rates"] = [
                            str(mean(v))
                            for v in zip(*(cache[u, h] for u in ids), strict=True)
                        ]
                for k in sorted(eligible):
                    if source["calls"][k] != h:
                        continue
                    votes = {}
                    for arm, plan in group.items():
                        status = plan["status"]
                        if status == "ok":
                            result = base.decide(
                                h,
                                source["features"][k][0],
                                peers,
                                {**plan, "inside": True},
                            )
                            status = "act" if "P" in result["actions"] else "risk"
                        votes[arm] = status
                    rows[k] = {
                        "actions": "".join(a for a, s in votes.items() if s == "act"),
                        "votes": votes,
                    }
        actual = {k for k, v in rows.items() if "D" in v["actions"]}
        expected = {
            k for k, v in prior["rows"].get(t, {}).items() if "P" in v["actions"]
        }
        if actual != expected:
            raise ValueError("baseline action drift")
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "plans": plans}
        )
    return tape


def audit(rows):
    out = {}
    for part in ("all", "2019", "outside"):
        groups = {}
        for r in rows:
            t = r["origin"][:7]
            if (
                part == "2019"
                and t[:4] != "2019"
                or part == "outside"
                and "2018-08" <= t <= "2020-05"
            ):
                continue
            p, d = ("P" in r["actions"], "D" in r["actions"])
            if not (p or d):
                continue
            key = "kept" if p and d else "added" if p else "removed"
            c = groups.setdefault(key, Counter())
            c["n"] += 1
            c["net"] += r["net"]
            c["correct"] += int(r["net"] == 1)
            c["mistake"] += int(r["net"] == -1)
            if not p:
                c[r["votes"]["P"]] += 1
        out[part] = groups
    return out
