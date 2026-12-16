"""Which fresh evidence, if any, backs the first reversal after a countertrend?"""

from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_gtvlocal import signs
from .city_resale_originclock import signal
from .city_resale_originpulse import source
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

LAYERS = "NUXZBLA"


def choose(old, now, ticks, votes):
    h = now["A"]
    if h * old["A"] != -1:
        raise ValueError("not a fresh reversal")
    strong = signs(ticks)[1] == -h
    supported = votes is not None and all(x == h for x in votes[:3])
    return (
        ("P" if strong and h * (ticks[-1] - 1000) <= 0 and not supported else "")
        + ("B" if strong else "")
        + ("C" if now["N"] == -h else "")
        + ("D" if old["N"] == -h and now["N"] == h else "")
    )


def replay(g, cal, stage, opportunities, reports):
    tape = []
    prev = {}
    for w in g["windows"]:
        ms = history(cal, w, 2 if stage == "initial" else 1)
        votes, day = signal(reports, w)
        candidates = {}
        rows = {}
        for k, r in opportunities.get(w["origin"], {}).items():
            if "P" not in r["actions"]:
                continue
            ticks = [cal[m][1][k] for m in ms]
            flags = choose(
                prev[k]["forecast_sign"], w["cities"][k]["forecast_sign"], ticks, votes
            )
            candidates[k] = {
                "actions": flags,
                "ticks": ticks,
                "votes": votes,
                "day": day,
            }
            if flags:
                rows[k] = {"actions": flags}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "candidates": candidates,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
        prev = w["cities"]
    return tape


def last_diff(early, late):
    diff = None
    for layer in LAYERS:
        if early[layer] == late[layer]:
            diff = None
        elif diff is None:
            diff = layer
    return diff


def snapshot(panel, indices, reports, i, k):
    late = panel["initial"]["windows"][i + 1]
    early = panel["revision"]["windows"][i]
    match(late, early)
    a = indices["revision"][early["origin"], k]
    b = indices["initial"][late["origin"], k]
    votes, day = signal(reports, late)
    prior = indices["initial"][early["origin"], k]["N"]
    cause = None
    if a["N"] == b["N"] and a["U"] != b["U"]:
        cause = source(b, a, prior, votes) if b["U"] != b["N"] else "revision"
        if not cause:
            raise ValueError("unexplained funding split")
    return {
        "early": [a[j] for j in LAYERS + "J"],
        "late": [b[j] for j in LAYERS + "J"],
        "last": last_diff(a, b),
        "funding": cause,
        "votes": votes,
        "day": day,
        "issued": [early["issued_on"], late["issued_on"]],
    }


def pairs(panel, indices, reports, tapes):
    """Diagnostic only. Neither arm can consume the cross-issue join."""
    result = {}
    for i, early in enumerate(tapes["revision"][:-1]):
        late = tapes["initial"][i + 1]
        for k in sorted(early["candidates"].keys() | late["candidates"].keys()):
            if i < 20:
                raise ValueError("missing preceding path")
            before, now = [snapshot(panel, indices, reports, j, k) for j in (i - 1, i)]
            gains = []
            for w in (early, late):
                c = w["cities"][k]
                gains.append(
                    -c["forecast_sign"]["A"] * c["observed_sign"]
                    if k in w["candidates"]
                    else None
                )
            if None in gains and not (before["last"] or now["last"]):
                raise ValueError("unchanged directions but asymmetric action")
            result.setdefault(early["reference_month"], {})[k] = {
                "before": before,
                "now": now,
                "net": gains,
            }
    if tapes["revision"][-1]["candidates"] or tapes["initial"][0]["candidates"]:
        raise ValueError("unpaired boundary event")
    return result
