"""Re-evaluate fresh signings, credit and seasonal filters without overwriting prior calls."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_selldown import replay as sign
from .city_resale_signrefill import CITY as BJ
from .city_resale_signrefill import histories, sources
from .city_resale_signseason import replay
from .city_resale_szrefill import (
    CITY,
    DIGEST,
    MANIFEST,
    PAIRS,
    RULES,
    additions,
    combine,
    evidence,
    refill,
)
from .run_city_local_cashflow import SOURCE, SZ
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_signeddepth import history
from .run_city_resale_signseason import EVENTS
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-signseason-20261215-v1.json"
PARENT_SHA = "f1b9935362651dc6f20aa73d4563f5ce285421af4cbc0e00049b4a62b43ee670"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SZREFILL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "63c2e65f5c7f9dec24f251261570bd16f0eeea7cf4d7d827dd515f17be1cf4bb"


def passed(z, a):
    key = a.lower() + "-" + a
    st = z["stress"][a]
    return (
        min(st["spaced"], st["drop_two"]) > 0
        and all(g[key]["hit_delta_pp"][0] > 0 for g in z["all"]["intervals"].values())
        and all(
            z[tag]["pairs"][p]["net"] > 0 and z[tag]["pairs"][p]["mae_delta_pp"] <= 0
            for tag in ("all", "recent")
            for p in PAIRS
            if p[0] == a.lower()
        )
    )


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review true retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: DIGEST})
    source = evidence()

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    old = history(doc)[0]
    prior = {**old, BJ: histories(old[BJ], sources())["S"]}
    new = {**prior, CITY: refill(prior[CITY], source)}
    raw = {BJ: read(SOURCE.name)["sources"][BJ], CITY: read(SZ.name)["sources"]}
    loans = {k: {v["observation_month"]: v for v in rs} for k, rs in raw.items()}
    if any(len(loans[k]) != len(rs) for k, rs in raw.items()):
        raise ValueError("duplicate loan")
    baseline = read(EVENTS)["publication_proxy"]
    origins = [
        w["origin"]
        for w in proxy["primary"]["initial"]["windows"]
        if w["origin"] >= "2021-07"
    ]
    windows = additions(prior[CITY], new[CITY], origins)
    results = {}
    for s, key, rows, cal, peers in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= source["acquired"][:10]:
            raise ValueError("overlapping acquisition")
        ref = doc["publication_proxy"][s]["results"][key]
        before, archive, _ = replay(rows, baseline[s]["results"][key]["ledger"], prior)
        # JSON stores each (low, high, days) tuple as an array.
        if json.loads(json.dumps(archive, allow_nan=False)) != ref["ledger"]:
            raise ValueError("changed original decisions")
        # No articles or weekly quantities enter F, B, S or T.
        _, events, _ = sign(rows, peers, cal, old, new, loans, {}, {})
        after, tape, _ = replay(rows, events, new)
        seq, log = combine(before, after)
        z = {
            "changes": log,
            "ledger": tape,
            "credit": [
                e["origin"] for e in events if e["city"] == CITY and e["credit"]
            ],
        }
        for tag, batch in (("all", seq), ("recent", seq[-70:])):
            z[tag] = summarize(batch, PAIRS)
            if any(z[tag]["scores"][a] != ref[tag]["scores"][a] for a in RULES + "NJK"):
                raise ValueError("old arm drift")
        z["stress"] = {a: stress(seq, a.lower(), a) for a in RULES}
        g = results.setdefault(s, {"checks": {}, "results": {}})
        g["results"][key] = z
        for a in RULES:
            g["checks"][key + "_" + a] = passed(z, a)
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_szrefill"
    )
    out.update(news_available_at=source["acquired"], added_windows=windows)
    return out


if __name__ == "__main__":
    run(build)
