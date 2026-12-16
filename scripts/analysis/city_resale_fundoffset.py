"""Cross-cohort funding offsets from strictly mature six-month price errors."""

from collections import Counter, defaultdict
from statistics import median

from . import city_resale_flowkernel as flow
from . import city_resale_fundquota as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_identity import histories
from .city_reversal_metrics import paired

ARMS = prior.ARMS
PAIRS = prior.PAIRS


def observe(cells, ids, allowed, history):
    vote = next(iter(cells.values()))["votes"]["B"]
    if not vote:
        return
    errors = [
        c["observed_pct"] - c["forecast_pct"]["A"]
        for k, c in cells.items()
        if ids[k] in allowed and c["forecast_sign"]["A"]
    ]
    if errors:
        history[vote].append(median(errors))


def offsets(history, vote):
    up, down = history[1], history[-1]
    if not vote or min(len(up), len(down)) < 12 or len(up) + len(down) < 36:
        return None
    diff = (median(up) - median(down)) / 2
    return {
        "B": vote * max(0, diff),
        "P": median(up + down),
        "H": median(history[vote]),
    }


def apply(f, shifts):
    a = f["A"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"], C=f["C"], Y=f["B"])
    if shifts and direction(a):
        for arm, value in shifts.items():
            adjusted = a + value
            if direction(adjusted):
                p[arm] = adjusted
        p["R"] = direction(p["B"]) * abs(a)
    return p


def walk(rows, schedule, ids, train):
    groups = sorted(set(ids.values()))
    bank = {g: {-1: [], 1: []} for g in groups}
    cursor = 0
    for w, limit in zip(rows, histories(schedule), strict=True):
        while cursor < limit:
            for g in groups:
                observe(rows[cursor]["cities"], ids, train - {g}, bank[g])
            cursor += 1
        cells = w["cities"]
        vote = next(iter(cells.values()))["votes"]["B"]
        effects = {g: offsets(bank[g], vote) for g in groups}
        for k, c in cells.items():
            g = ids[k]
            h = bank[g]
            p = apply(c["forecast_pct"], effects[g])
            cells[k] = {
                **project(c, p),
                "fold": g,
                "fit": [limit, len(h[1]), len(h[-1]), vote, effects[g]],
            }
    return rows


def replay(windows, clock, book, ids, train):
    rows = prior.replay(windows, clock, book, ids, train)
    return walk(rows, [clock[w["origin"]] for w in rows], ids, train)


def audit(rows):
    out = flow.audit(rows)
    actions = []
    gains = Counter()
    months = {}
    groups = defaultdict(list)
    for w in rows:
        t = w["origin"]
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "fit" not in head:
            continue
        m = head["year_end"]
        months[m] = {c["fold"]: c["fit"] for c in cells.values()}
        for k, c in cells.items():
            f = c["forecast_sign"]
            if c["forecast_pct"]["A"] == c["forecast_pct"]["B"]:
                continue
            groups["adjusted"].append(c)
            if f["B"] == f["A"]:
                groups["retained"].append(c)
                continue
            groups["changed"].append(c)
            gain = f["B"] * c["observed_sign"]
            actions.append([head["issued"], k, m, m, gain, f["B"]])
            gains[t] += gain
    out["funds"] = {
        "months": months,
        "actions": actions,
        "parts": {k: paired(cs, "B", "A") for k, cs in groups.items()},
        "drop_month": sum(gains.values()) - max([0, *gains.values()]),
    }
    return out


def extra_checks(stats, transfer, checks):
    flow.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        z = g["all"]
        checks.pop(name + "_static")
        checks[name + "_without_month"] = z["audit"]["funds"]["drop_month"] > 0
        for arm in "CYPH":
            v = z["pairs"]["B-" + arm]
            checks[name + "_beats_" + arm] = v["net"] > 0 and v["mae_delta_pp"] <= 0
        if z["pairs"]["B-R"]["gained"] or z["pairs"]["B-R"]["lost"]:
            raise ValueError("fixed magnitude control changed direction")
    return {}
