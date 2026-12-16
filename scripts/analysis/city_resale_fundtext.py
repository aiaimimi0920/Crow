"""Recover Beijing press coverage without reinterpreting a declared UTF-8 body."""

import json
import re
from datetime import date

from src.analysis.six_month.__main__ import ROOT

from .city_resale_bankyear import outcomes
from .city_resale_bjfunding import CITY, evidence, prepare
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK
from .run_city_regime import _verified
from .run_city_resale_bjfunding import SHEET, SHEET_SHA

RECOVERY = "docs/analysis/six-month/CITY_RESALE_FUNDTEXT_SOURCES_20261216.json"
DIGEST = "b945eb34b667518b395645ea6148481c87060a0cbba9f2f1e1685dc8d1f7686f"
AMBIGUOUS = {"9314062", "9685718"}


def paragraphs(raw):
    from lxml import html

    charsets = re.findall(
        rb"<meta\b[^>]*?\bcharset\s*=\s*['\"]?([\w-]+)", raw[:2000].lower()
    )
    if set(charsets) != {b"utf-8"}:
        raise ValueError("expected declared UTF-8")
    # Old pages may have legacy-encoded footer comments. Never decode the entire
    # page a second time with a different charset because of those comments.
    tree = html.fromstring(raw.decode("utf-8", errors="replace"))
    roots = tree.find_class("left_zw")
    if len(roots) != 1 or chr(65533) in html.tostring(
        roots[0], encoding="unicode", with_tail=False
    ):
        raise ValueError("missing, ambiguous or corrupt article body")
    return [
        s
        for p in roots[0].xpath(".//p")
        if (s := re.sub(r"\s+", "", p.text_content()))
        and not re.search("上海|佛山|淮安|金华", s)
    ]


def articles(doc):
    doc["sources"][RECOVERY] = DIGEST
    all_rows = json.loads(_verified(ROOT / RECOVERY, DIGEST))
    old = json.loads(_verified(ROOT / SHEET, SHEET_SHA))
    new = {k: r for k, r in all_rows.items() if "speed" in r}
    if len(new) != 18 or len(all_rows) != 86 or old.keys() & new.keys():
        raise ValueError("unexpected recovery panel")
    return {**old, **new}, set(new)


def decision(h, s, v, r):
    if not h or s != -h:
        return ""
    if s != v:
        return "B"
    spread = (r["spread"] or 0) * h
    housing = (r["housing"] or 0) * h
    return "PB" + ("C" if spread > 2 else "") + ("D" if housing > 1 else "")


def replay(g, items, added, book, quotes, mode):
    events = prepare(
        {k: r for k, r in items.items() if mode != "omit" or k not in AMBIGUOUS}
    )
    start = date.min
    tape = []
    windows = {}
    for w in g["windows"]:
        t = w["origin"]
        now = date.fromisoformat(w["issued_on"])
        info = evidence(
            events,
            date.fromisoformat(t).replace(day=1),
            start,
            now,
            7 if mode == "delay" else 0,
        )
        start = now
        rows = {}
        if info["reports"]:
            s = info["speed"] if mode != "two" or info["days"] >= 2 else 0
            h = w["cities"][CITY]["forecast_sign"]["A"]
            v = book[t]["change"]
            a = decision(h, s, v, quotes[t])
            windows[t] = {
                "ids": info["reports"],
                "conflict": info["conflict"],
                "speed": s,
                "volume": v,
                "actions": a,
            }
            if a:
                rows[CITY] = {
                    "actions": a,
                    "recovered": bool(added.intersection(info["reports"])),
                }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, windows


def changes(z, old):
    def events(doc, arm):
        return {
            r["origin"]: r
            for r in doc["audit"]["primary"]["ledger"]
            if arm in r["actions"]
        }

    result = {}
    for a, (ref, b) in zip("PBCD", old, strict=True):
        new = events(z, a)
        before = events(ref, b)
        common = new.keys() & before.keys()
        if any(
            (new[t]["net"], new[t]["delta"]) != (before[t]["net"], before[t]["delta"])
            for t in common
        ):
            raise ValueError("prior payoff changed")
        result[a] = {
            "add": sorted(new.keys() - common),
            "drop": sorted(before.keys() - common),
            "before": outcomes(list(before.values())),
            "early": outcomes([r for t, r in new.items() if t < "2019-10"]),
            "late": outcomes([r for t, r in new.items() if t >= "2019-10"]),
        }
    return result
