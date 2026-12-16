"""Historical-only comparison across the recovery, common era and last 70 origins."""

import json
from collections import Counter
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_direction_metrics import hit, scores
from .city_early_cross_source import EXTRA, PEERS
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_twincycle import ARMS, replay
from .city_resale_twincycle_source import MODULE, PROTOCOL, PROTOCOL_SHA
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandrepeat-20261215-v1.json"
PARENT_SHA = "a6aba127ee15771aa0ff05f6cdb121ecb75e9bea83b0c0f05b99175010f3ab16"
FACTS = "city-resale-twincycle-source-20261215-v1.json"
FACTS_SHA = "903a2221ad75be3d3f61e934ebd52e61720ed399e0030117fed648a9796f06b1"


def combine(doc, books, cal):
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    if facts["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("different protocol")
    _verified(ROOT / MODULE, facts["source_sha256"])
    doc["code_sha256"][MODULE] = facts["source_sha256"]
    doc["inputs"][FACTS] = FACTS_SHA
    calendar = facts["sources"].copy()
    for pair in calendars(doc, books):
        for d in pair[0]:
            m = str(d)[:7]
            if m in facts["sources"]:
                raise ValueError("unexpected source overlap")
            t = calendar.setdefault(
                m, {"public_by_day": str(cal[d][0]), "ticks": {"resale": {}, "new": {}}}
            )
            for name, book in zip(("resale", "new"), pair, strict=True):
                if (
                    t["public_by_day"] != book[d]["public_by_day"]
                    or book[d]["ticks"].keys() & t["ticks"][name].keys()
                ):
                    raise ValueError("unmatched release or duplicate city")
                t["ticks"][name].update(book[d]["ticks"])
    if len(calendar) != len(cal):
        raise ValueError("missing observation months")
    for m, t in calendar.items():
        at, price = cal[date.fromisoformat(m + "-01")]
        if (
            t["public_by_day"] != str(at)
            or {k: v[0] for k, v in t["ticks"]["resale"].items()} != price
        ):
            raise ValueError("different vintage")
    return calendar, max(x["input_available_at"] for x in facts["sources"].values())


def summary(seq):
    cells = [c for w in seq for c in w["cities"].values()]
    moves = {a: paired([c for c in cells if changed(c, a)], a, "L") for a in ARMS}
    return {
        "n": len(cells),
        "unavailable": sum(not w["votes"] for w in seq),
        "scores": {a: scores(cells, a) for a in "NL" + ARMS},
        "moves": moves,
        "by_direction": {
            str(d): paired(
                [c for c in cells if changed(c, "P") and c["forecast_sign"]["P"] == d],
                "P",
                "L",
            )
            for d in (-1, 1)
        },
    }


def report(seq, members, prior, early=False, primary=False):
    rows = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    z = {"all": summary(rows), "stress": stress(rows)}
    monthly: Counter[str] = Counter()
    for w in rows:
        for c in w["cities"].values():
            if changed(c, "P"):
                monthly[w["reference_month"]] += int(hit(c, "P")) - int(hit(c, "L"))
    z["stress"].update(
        by_release=dict(monthly),
        without_release=monthly.total() - max([0, *monthly.values()]),
    )
    if early or primary:
        z.update(early=summary(rows[:9]), bridge=summary(rows[9:19]))
    if primary:
        z.update(common=summary(rows[19:]))
    if not early:
        z.update(recent=summary(rows[-70:]))
        if prior and any(
            z[tag]["scores"][a] != prior[tag]["scores"][a]
            for tag in ("all", "recent")
            for a in "NL"
        ):
            raise ValueError("benchmark drift")
    return z


def passes(z, k):
    if k in ("early31", "early13"):
        return all(
            z[tag]["moves"]["P"]["net"] >= int(tag == "all")
            and z[tag]["scores"]["P"]["mae_pp"] <= z[tag]["scores"]["L"]["mae_pp"]
            for tag in ("all", "early", "bridge")
        )
    if not gate(z, False):
        return False
    if k == "primary":
        return z["common"]["moves"]["P"]["net"] > 0
    moves = z["all"]["moves"]
    return k not in ("other48", "market16") or (
        moves["P"]["net"] > max(moves[a]["net"] for a in ARMS[1:])
        and all(
            z["stress"][key] > 0 for key in ("spaced", "two_months", "without_release")
        )
    )


def build():
    doc, proxy, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("check actual retrieval")
    cal, extra = sources(doc, books)
    calendar, at = combine(doc, books, cal)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if max(w["issued_on"] for w in g["windows"]) >= at[:10]:
            raise ValueError("review actual clock")
        tape = replay(
            g,
            cal,
            calendar,
            extra[s]["windows"],
            {"initial": 2, "revision": 1}[s],
            proxy["primary"][s]["windows"],
        )
        groups = {**g["groups"], "early31": EXTRA, "early13": PEERS}
        out = results[s] = {
            "windows": tape,
            "groups": groups,
            "results": {},
            "checks": {},
        }
        for k, members in groups.items():
            early = k in ("early31", "early13")
            seq = tape[:19] if early else tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"].get(k), early, k == "primary")
            out["results"][k] = z
            out["checks"][k] = passes(z, k)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_twincycle"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        bands_available_at=doc["bands_available_at"],
        early_price_available_at=at,
        independent_city_verified=False,
    )
    return final


if __name__ == "__main__":
    run(build)
