"""Assess agreement with district registrations without treating silence as a veto."""

from collections import Counter
from datetime import date, timedelta

from .city_resale_bankyear import outcomes
from .city_resale_gzshare import CITY, classify
from .city_resale_origintrace import apply
from .city_resale_unitmix import flags, signal
from .city_resale_votetwin import CLOCK


def agreement(info, registration):
    out = {
        **info,
        "register": registration.get("month"),
        "state": registration["state"],
        "actions": "",
    }
    if "P" not in flags(registration, -1):
        return out
    votes = {}
    for arm, pattern in (("P", "-+++"), ("B", "+++"), ("C", "-")):
        if info["source"] != "used":
            votes[arm] = "missing"
        else:
            shares = info["shares"][:1] if arm == "C" else info["shares"]
            votes[arm] = classify(shares, pattern)
    out.update(
        votes=votes,
        actions="".join(k for k, v in votes.items() if v == "trigger") + "D",
    )
    return out


def replay(g, parent, book, delay):
    tape = []
    for w in g["windows"]:
        rows = {}
        old = parent.get(w["origin"])
        if old:
            t = date.fromisoformat(w["origin"]).replace(day=1)
            day = date.fromisoformat(w["issued_on"]) - timedelta(days=delay)
            rows[CITY] = agreement(old[CITY], signal(book, t, day))
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def sensitivity(rows, arm):
    active = [r for r in rows if arm in r["actions"]]
    result = {
        "all": outcomes(active),
        "same_month": outcomes([r for r in active if r["month"] == r["register"]]),
        "unique": outcomes(list({r["register"]: r for r in reversed(active)}.values())),
        "outside": outcomes(
            [r for r in active if not "2025-12" <= r["origin"][:7] <= "2026-02"]
        ),
    }
    if arm != "D":
        votes = {
            k: outcomes([r for r in rows if r["votes"][arm] == k])
            for k in ("no", "unknown", "missing")
        }
        result["veto"] = votes
        lo = hi = result["all"]["net"]
        for reason in ("unknown", "missing"):
            lo -= votes[reason]["harmed"]
            hi += votes[reason]["rescued"]
            result[reason] = [lo, hi]
    return result


def summarize(z):
    rows = z["audit"]["other48"]["ledger"]
    confirmed = [r for r in rows if "D" in r["actions"]]
    z["states"] = dict(Counter(r["state"] for r in rows))
    z["agreement"] = {arm: sensitivity(confirmed, arm) for arm in "PBCD"}
