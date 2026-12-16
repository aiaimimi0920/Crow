"""Use the first available economic release, not its later agreement with a call."""

from datetime import date

from . import city_resale_origintrace as trace
from .city_resale_carryimpulse import impulse
from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_originpulse import source
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def signal(reports, issue):
    votes, months = impulse(reports, issue)
    if not votes or months[-1] != issue["reference_month"]:
        return None, None
    latest = max(
        r["public_by_day"] for r in reports if r["observation_month"] in months
    )
    if latest >= issue["issued_on"]:
        raise ValueError("unavailable flows")
    return votes, latest


def accepts(first, path):
    return first * path["N"] == -1 and path["N"] == path["U"] == path["A"]


def early(first, path, votes, tick):
    if not accepts(first, path) or not votes or any(v != first for v in votes[:3]):
        return None
    return {"actions": "BD" if (tick - 1000) * first < 0 else "BC", "timing": "before"}


def late(first, path, old, votes, prior_votes, released, earlier):
    kind = source(path, old, first, votes)
    if kind != "fund" or any(path[a] != first for a in "XZBLJA"):
        return None
    known = released < earlier
    if known != (votes == prior_votes):
        raise ValueError("inconsistent release visibility")
    matched = accepts(first, old)
    return {
        "actions": ("PBD" if known else "BC") if matched else ("D" if known else ""),
        "timing": "before" if known else "same" if released == earlier else "after",
    }


def replay(panel, cal, stage, paths, reports):
    initial = stage == "initial"
    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        m = history(cal, w, 2 if initial else 1)[-1]
        ready = i >= 19 + int(initial)
        if ready:
            j = i - int(initial)
            origin = panel["initial"]["windows"][j]
            rev = panel["revision"]["windows"][j]
            if (
                origin["origin"] != rev["origin"]
                or origin["issued_on"] >= rev["issued_on"]
            ):
                raise ValueError("invalid first call")
            if initial:
                match(w, rev)
                votes, released = signal(reports, w)
            old_votes, old_date = signal(reports, rev)
        cells = {}
        for k, c in w["cities"].items():
            info = None
            if ready:
                first = origin["cities"][k]["forecast_sign"]["N"]
                old = paths["revision"][rev["origin"], k]
                if initial:
                    info = late(
                        first,
                        paths[stage][w["origin"], k],
                        old,
                        votes,
                        old_votes,
                        released,
                        rev["issued_on"],
                    )
                else:
                    info = early(first, old, old_votes, cal[m][1][k])
                if info:
                    info.update(
                        month=w["reference_month"],
                        early_day=rev["issued_on"],
                        flow_day=released if initial else old_date,
                    )
            cells[k] = trace.apply(c, info)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return tape


def audit(seq, keys, cal):
    z = trace.audit(seq, keys, cal)
    strict = [
        r
        for r in z["ledger"]
        if trace.clean(r["origin"]) and not "2018-08" <= r["origin"][:7] <= "2021-05"
    ]
    z["strict"] = {a: summarize(strict, a) for a in "PBCD"}
    return z


def paired(initial, revision):
    early_rows = {(r["month"], r["city"]): r for r in revision}
    pairs = []
    for r in initial:
        if "P" not in r["actions"]:
            continue
        x = early_rows.pop((r["month"], r["city"]))
        if (
            x["h"] != -r["h"]
            or x["current"] != r["previous"]
            or x["flow_day"] != r["flow_day"]
            or x["issued"] != r["early_day"]
            or date.fromisoformat(x["issued"]) >= date.fromisoformat(r["issued"])
        ):
            raise ValueError("not a same-publication contrast")
        pairs.append((x, r))
    return {
        "common": len(pairs),
        "early_net": sum(x["net"] for x, _ in pairs),
        "late_net": sum(y["net"] for _, y in pairs),
        "changed": sum(x["current"] != y["current"] for x, y in pairs),
        "early_only": len(early_rows),
        "early_only_net": sum(x["net"] for x in early_rows.values()),
    }
