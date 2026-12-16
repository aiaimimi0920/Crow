"""Try to falsify the external release effect away from the original interventions."""

from collections import defaultdict
from statistics import mean

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_basketmove import poll
from .city_resale_ceiling import band
from .city_reversal_metrics import paired

ARMS = "NBDAL"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def release(votes, s):
    a = sum(x == -s for x, _ in votes)
    b = sum(y == -s for _, y in votes)
    n = len(votes)
    crossed = 3 * a >= 2 * n > 3 * b
    # Worst deletions for the old and new counts need not be the same city.
    stable = crossed and 3 * (a - 1) >= 2 * (n - 1) > 3 * b
    return "stable" if stable else "edge" if crossed else "none", a, b


def replay(windows, clock, book, ids, train):
    data, (pair, other) = book
    old = {w["origin"]: w for w in data[1]["initial"]}
    panel = data[2]["simple" if windows is data[2]["current"] else "joint"]
    ref = {w["origin"]: w["cities"] for w in panel}
    baseline = trend.replay(windows, clock, (data, pair), ids, train)
    rows = []
    for w, row in zip(windows, baseline, strict=True):
        t = w["origin"]
        votes = poll(other, old[t], clock[t], ids) if data[0] == "revision" else None
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            s = direction(n)
            p = dict.fromkeys(ARMS, n)
            prior = ref[t][k]["forecast_pct"]["N"]
            record = None
            if votes and direction(prior) * s == -1:
                tag, a, b = release(votes, s)
                held = row["cities"][k]["forecast_sign"]["B"] != s
                if held:
                    p["D"] = prior
                    if tag != "stable":
                        p["B"] = prior
                    if tag == "none":
                        p["A"] = prior
                    if tag == "none" or 2 * b > len(votes):
                        p["L"] = prior
                y = c["observed_pct"]
                record = [
                    s,
                    held,
                    tag,
                    a,
                    b,
                    s * c["observed_sign"],
                    abs(n - y) - abs(prior - y),
                ]
            cells[k] = {**project(c, p), "unlock": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def evidence(events):
    months = defaultdict(lambda: defaultdict(list))
    for i, _, s, _, _, _, _, gain, _ in events:
        months[i][s].append(gain)
    picked = []
    for i, groups in sorted(months.items()):
        if not picked or i - picked[-1][0] >= 6:
            picked.append([i, mean(mean(v) for v in groups.values())])
    return {
        "n": len(events),
        "months": len(months),
        "selected": picked,
        "gained": sum(r[-2] == 1 for r in events),
        "lost": sum(r[-2] == -1 for r in events),
        "segment_mean": mean(v for _, v in picked) if picked else None,
        "mae_delta_pp": mean(r[-1] for r in events) if events else None,
    }


def separate(events):
    blocked = {
        j
        for i, _, _, held, tag, *_ in events
        if held and tag != "none"
        for j in range(i - 5, i + 6)
    }
    available = [r for r in events if not r[3] and r[0] not in blocked]
    return {
        tag: evidence([r for r in available if r[4] == tag])
        for tag in ("stable", "edge", "none")
    }


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        i = (int(t[:4]) - 2013) * 12 + int(t[5:7]) - 5
        for label in trend.periods(t):
            by[label].extend(w["cities"].values())
        for k, c in w["cities"].items():
            detail = c.get("unlock")
            if detail:
                events.append([i, k, *detail])
                if detail[1]:
                    for name in ("all", band(c), detail[2]):
                        by[name].append(c)
    return {
        "events": events,
        "separate": separate(events),
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {"joint": stats["joint"], **transfer}.items():
        z = g["all"]["audit"]["separate"]["stable"]
        checks[name + "_separate"] = (
            len(z["selected"]) >= 3 and z["segment_mean"] > 0 and z["mae_delta_pp"] <= 0
        )
    return {}
