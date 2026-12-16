"""Reconcile frozen reversal policies without using their retrospective payoffs."""

from collections import defaultdict

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_bandchoice import passes, spaced
from .city_reversal_metrics import paired

CONTROLS = "WFOIV"
PAIRS = tuple("X-" + k for k in "ANB" + CONTROLS) + tuple(
    k + "-A" for k in CONTROLS + "B"
)


def restore(count, peak, tag):
    if tag not in ("both", "short", "long", "none"):
        raise ValueError("unexpected horizon tag")
    return tag == "both" or tag == (
        "short" if peak is not None and count > peak else "long"
    )


def choose(early, a, w, d, f):
    if (f and not d) or ((w or d) and direction(early) * direction(a) != -1):
        raise ValueError("invalid withdrawal")
    stale = d and not f
    revoke = -a / 2
    x = f or (w and not stale)
    return {
        "W": revoke if w else a,
        "F": early if f else a,
        "O": early if f else revoke if w else a,
        "I": early if f and w else a,
        "V": revoke if w and not stale else a,
        "X": early if f else revoke if x else a,
        "B": revoke if x else a,
    }


def replay(rows, refresh, wave):
    ledger = refresh["all"]["audit"]["ledger"]
    signals = {
        (t, k): ("D" in flags, "F" in flags) for t, k, _, _, _, _, flags in ledger
    }
    records = wave["all"]["audit"]["wave"]["records"]
    market = {(t, k): restore(n, peak, tag) for t, k, n, peak, _, tag, _ in records}
    if len(ledger) != len(signals) or len(market) != len(records):
        raise ValueError("duplicate signal")
    out = []
    for row in rows:
        t = row["origin"]
        cs = {}
        for k, c in row["cities"].items():
            w = market.pop((t, k), False)
            d, f = signals.pop((t, k), (False, False))
            z = choose(c["early"].value, c["call"].value, w, d, f)
            cs[k] = project(c, {**c["forecast_pct"], **z})
            if f or w:
                cs[k]["source"] = (
                    ("both" if w else "fresh") if f else ("veto" if d else "wave")
                )
        out.append({"origin": t, "cities": cs})
    if signals or market:
        raise ValueError("unmatched signal")
    return out


def stress(rows, key):
    monthly = []
    by_city = defaultdict(int)
    for w in rows:
        gain = 0
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f["X"] != f[key]:
                v = f["X"] * c["observed_sign"]
                gain += v
                by_city[k] += v
        monthly.append(gain)
    return {
        "drop_city": sum(monthly) - max([0, *by_city.values()]),
        "drop12": sum(monthly)
        - max([0] + [sum(monthly[i : i + 12]) for i in range(len(monthly) - 11)]),
        "outside": sum(
            v
            for w, v in zip(rows, monthly, strict=True)
            if w["origin"][:7] not in ("2023-03", "2023-04")
        ),
    }


def audit(rows):
    groups = defaultdict(list)
    tape = []
    for w in rows:
        for k, c in w["cities"].items():
            if "source" in c:
                groups[c["source"]].append(c)
                tape.append([w["origin"], k, c["source"]])
    return {
        "ledger": tape,
        "spaced": spaced(rows, "X"),
        "parts": {
            name: {p: paired(cs, *p.split("-")) for p in ("X-A", "X-W", "W-A", "F-A")}
            for name, cs in groups.items()
        },
        "stress": {k: stress(rows, k) for k in "AW"},
    }


def evaluate(rows, refresh, wave):
    out = replay(rows, refresh, wave)
    results = {}
    for tag, seq in (("all", out), ("recent", out[-70:])):
        z = summarize(seq, PAIRS)
        for ref, keys in ((refresh, "NAF"), (wave, "NAW")):
            for k in keys:
                if z["scores"][k] != ref[tag]["scores"]["B" if k == "W" else k]:
                    raise ValueError("policy replication mismatch")
        results[tag] = {**z, "audit": audit(seq)}
    return results


def accepted(results):
    full = results["all"]
    return (
        passes(results, "X", CONTROLS)
        and full["pairs"]["X-B"]["mae_delta_pp"] <= 1e-10
        and min(full["audit"]["stress"]["A"].values()) > 0
    )
