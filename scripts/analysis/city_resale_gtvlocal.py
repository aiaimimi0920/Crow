"""Is the platform identifying a local countertrend or just dating an old price move?"""

from datetime import date
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_gtv import schedule
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def signs(ticks):
    s = direction(prod(ticks) - 1000 ** len(ticks))
    edge = prod(2 * x - s for x in ticks) - 2000 ** len(ticks)
    return s, s if s * edge > 0 else 0


def majority(members, votes):
    if any(k not in votes for k in members):
        return 0, 0

    def absolute(i):
        for s in (-1, 1):
            if sum(votes[k][i] == s for k in members) * 2 > len(members):
                return s
        return 0

    return absolute(0), absolute(1)


def leaders(cal, w, groups, end, latest):
    if end > latest:
        return {}
    dates = []
    m = add_months(end, -2)
    while m <= latest:
        if m not in cal:
            return {}
        if str(cal[m][0]) > w["issued_on"]:
            raise ValueError("unavailable price")
        dates.append(cal[m][1])
        m = add_months(m, 1)
    votes = {
        k: signs([d[k] for d in dates[:3]])
        for k in set.intersection(*(set(d) for d in dates[:3]))
    }
    markets = {key: majority(groups[key], votes) for key in ("market16", "other48")}
    out = {}
    for k in w["cities"]:
        if k not in votes or not all(k in d for d in dates[3:]):
            continue
        market = markets["market16" if k in groups["other48"] else "other48"]
        current = signs([d[k] for d in dates])
        s = votes[k][0]
        if s and s == -market[0] == current[0]:
            out[k] = (s, s == votes[k][1] == -market[1] == current[1])
    return out


def replay(g, cal, stage, data, delay):
    releases = [(day, q, s) for day, q, a, _, s in schedule(data, delay) if a == "C"]
    tape = []
    previous = ""
    for w in g["windows"]:
        latest = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = w["issued_on"]
        batch = [r for r in releases if previous <= r[0] < at]
        if at <= previous or len(batch) > 1:
            raise ValueError("ambiguous release clock")
        previous = at
        reported = {}
        s = 0
        if batch:
            _, q, s = batch[0]
            m = date(int(q[:4]), int(q[-1]) * 3, 1)
            reported = leaders(cal, w, g["groups"], m, latest)
        fixed = {}
        t = date.fromisoformat(w["origin"]).replace(day=1)
        if t.month % 3 == 0:
            fixed = leaders(cal, w, g["groups"], add_months(t, -3), latest)
        rows = {}
        for k, c in w["cities"].items():
            h = c["forecast_sign"]["A"]
            flags = ""
            if k in reported and h * reported[k][0] < 0:
                flags = "B"
                if reported[k][0] == s:
                    flags = "PBC" if reported[k][1] else "PB"
            if k in fixed and h * fixed[k][0] < 0:
                flags += "D"
            if flags:
                rows[k] = {"actions": flags}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "release": list(batch[0]) if batch else None,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    if sum(bool(w["release"]) for w in tape) != len(releases):
        raise ValueError("incomplete disclosure clock")
    return tape


def effects(cells):
    net = 0
    losses = []
    for c in cells:
        f, y = c["forecast_pct"]["A"], c["observed_pct"]
        net -= c["forecast_sign"]["A"] * c["observed_sign"]
        losses.append(abs(y + f / 2) - abs(y - f))
    return {"n": len(losses), "net": net, "sum": fsum(losses)}


def contrast(tape, keys):
    records = [
        (w["origin"], k, r["actions"], w["cities"][k])
        for w in tape
        for k, r in w["rows"].items()
        if k in keys
    ]
    releases = [w for w in tape if w["release"]]
    rotations = []
    for offset in range(len(releases)):
        rotations.append(
            effects(
                w["cities"][k]
                for i, w in enumerate(releases)
                for k, r in w["rows"].items()
                if k in keys
                and "B" in r["actions"]
                and releases[i - offset]["release"][2]
                * w["cities"][k]["forecast_sign"]["A"]
                < 0
            )
        )
    return {
        "rotations": rotations,
        "exclude_2022": {
            a: effects(
                c for t, _, flags, c in records if a in flags and t[:4] != "2022"
            )
            for a in "PBCD"
        },
        "exclude_beijing": {
            a: effects(c for _, k, flags, c in records if a in flags and k != "北京")
            for a in "PBCD"
        },
        "fixed": [
            effects(
                c
                for t, _, flags, c in records
                if "D" in flags and (t < "2022") == early
            )
            for early in (True, False)
        ],
    }
