"""One-way transfer of original same-issue votes, never revised peer actions."""

from collections import Counter
from statistics import mean

from .city_direction import direction

ARMS = "PAMSCHDUBEJ"


def decide(n, l, home, away, remote_center, local_center):
    f = {"N": n, "L": l, **dict.fromkeys(ARMS, l)}
    s = direction(l)
    if not s or not away:
        return f
    a = sum(away.values())
    h = sum(home.values()) - 1
    opposite = away[-s] == a
    veto = opposite and home[-s] * 2 > h
    boost = away[s] == a and (home[s] - 1) * 2 > h
    for k, ok in {
        "P": veto,
        "A": opposite,
        "M": away[-s] * 2 > a and home[-s] * 2 > h,
        "S": veto and home[s] == 1,
        "C": veto and direction(n) == -s,
    }.items():
        if ok:
            f[k] = -l / 2
    if veto:
        for k in "HDBE":
            f[k] = l / 2
        f["J"] = f["P"]
    if boost:
        if s * (remote_center - l) > 0:
            f["J"] = f["U"] = f["H"] = (l + remote_center) / 2
            f["B"] = s * min(abs(f["H"]), 1.5 * abs(l))
        if s * (local_center - l) > 0:
            f["E"] = (l + local_center) / 2
    return f


def assign(calls, local, remote):
    home = Counter(direction(calls[k][1]) for k in local)
    away = Counter(direction(calls[k][1]) for k in remote)
    center = mean(calls[k][1] for k in remote) if remote else None
    local_means = {
        s: mean(calls[k][1] for k in local if direction(calls[k][1]) == s) for s in home
    }
    out = {}
    for k in local:
        n, l = calls[k]
        s = direction(l)
        f = decide(n, l, home, away, center, local_means[s])
        signs = {a: direction(v) for a, v in f.items()}
        if len(set(map(bool, signs.values()))) != 1 or any(
            signs[a] != s for a in "HDUBE"
        ):
            raise ValueError("coverage or magnitude direction changed")
        out[k] = {
            "forecast_pct": f,
            "forecast_sign": signs,
            "allies": home[s] - 1,
            "against": home[-s] if s else 0,
            "remote_vote": direction(center) if len(away) == 1 else 0,
        }
    return out


def replay(g):
    tape = []
    left, right = [g["groups"][k] for k in ("joint", "market16")]
    if len(set(left)) != 52 or len(set(right)) != 16 or set(left) & set(right):
        raise ValueError("markets not disjoint")
    for i, w in enumerate(g["windows"]):
        calls = {
            k: (r["forecast_pct"]["N"], r["forecast_pct"]["L"])
            for k, r in w["cities"].items()
        }
        if i < 19:
            if set(calls) != set(g["groups"]["primary"]):
                raise ValueError("unexpected early panel")
            cells = assign(calls, list(calls), [])
        else:
            if set(calls) != set(left + right):
                raise ValueError("missing market")
            cells = assign(calls, left, right) | assign(calls, right, left)
        for k, c in cells.items():
            r = w["cities"][k]
            c.update(observed_sign=r["observed_sign"], observed_pct=r["observed_pct"])
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape
