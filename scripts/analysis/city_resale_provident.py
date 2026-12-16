"""Separate demand and funding pressure in city provident fund bulletins."""

import json
from datetime import date, timedelta
from fractions import Fraction
from statistics import mean

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_deedopen import peers
from .city_resale_origintrace import apply
from .city_resale_provident_source import SHEET
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK
from .run_city_regime import _verified

DIGEST = "8c69bc53b4b30265cfcd79644c787a64a17c654c94a5e7cc14c500a24e78ef53"


def sources(doc):
    data = json.loads(_verified(ROOT / SHEET, DIGEST))
    doc["sources"][SHEET] = DIGEST
    result = {}
    for k, entries in data.items():
        book = result[k] = {}
        for notice in entries["sources"]:
            for v in notice["values"]:
                m = date.fromisoformat(v["month"] + "-01")
                if m in book:
                    raise ValueError("duplicate observation")
                book[m] = dict(v, posted=date.fromisoformat(notice["posted"]))
    return result, min(
        r["retrieved"] for entries in data.values() for r in entries["sources"]
    )


def usable(row):
    return row["eligible"] and row.get("mode", "plain") == "plain"


def indicator(book, origin, issue, delay):
    cutoff = issue - timedelta(days=delay)
    known = {m: v for m, v in book.items() if v["posted"] < cutoff}
    m = add_months(origin.replace(day=1), -1)
    if m not in known:
        m = add_months(m, -1)
    dates = [add_months(m, -j) for j in (0, 3, 12, 15)]

    def available(length):
        return all(d in known and usable(known[d]) for d in dates[:length]) and all(
            v.get("mode", "plain") == "plain"
            for d, v in known.items()
            if dates[length - 1] <= d <= m
        )

    if not available(2):
        return None
    a, b = (known[d] for d in dates[:2])
    q = a["rate_bp"] - b["rate_bp"]
    c = -1 if a["rate_bp"] >= 9000 and q > 0 else int(a["rate_bp"] < 8000 and q < 0)
    votes = {"P": 0, "B": direction(q), "C": c}
    out = {
        "month": a["month"],
        "q": q,
        "votes": votes,
        "change": None,
        "loan": None,
        "fixed": None,
    }
    if "loan" in a:
        out["loan"] = direction(a["loan"] - b["loan"])
    if available(4):
        x, y = (known[d] for d in dates[2:])
        change = q - (x["rate_bp"] - y["rate_bp"])
        out["change"] = change
        if change * q > 0:
            votes["P"] = direction(q)
        if "loan" in a:
            held = Fraction(a["loan"] - b["loan"], b["balance"]) - Fraction(
                x["loan"] - y["loan"], y["balance"]
            )
            out["fixed"] = direction(held)
    return out


def decide(signs, signals):
    moves = {}
    place = signals.get("厦门")
    for k, h in signs.items():
        if not h:
            continue
        signal = signals.get(k)
        flags = ""
        if signal:
            flags = "".join(a for a, v in signal["votes"].items() if v == -h)
        if k != "厦门" and place and place["votes"]["P"] == -h:
            flags += "D"
        if flags:
            moves[k] = {"actions": flags}
    return moves


def replay(g, books, delay):
    tape = []
    for w in g["windows"]:
        origin = date.fromisoformat(w["origin"])
        issue = date.fromisoformat(w["issued_on"])
        signals = {
            k: indicator(book, origin, issue, delay) for k, book in books.items()
        }
        signs = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        rows = decide(signs, signals)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "signals": signals,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def detail(tape, g, audit, city):
    members = g["groups"]["other48"]
    windows = tape[19:]
    events = {(r["origin"], r["city"]): r for r in audit["ledger"]}
    signals, rows = [], []
    for w in windows:
        t = w["origin"]
        z = w["signals"][city]
        if not z:
            continue
        signals.append(z)
        event = events.get((t, city))
        if not event or not any(a in event["actions"] for a in "PBC"):
            continue
        cells = w["cities"]
        controls = peers(cells, members, ("厦门", "福州"), city)
        gap = None
        if len(controls) == 3:
            gap = event["net"] + event["h"] * mean(
                cells[k]["observed_sign"] for k in controls
            )
        rows.append(
            dict(
                event,
                lead=z["month"] > w["reference_month"],
                controls=controls,
                gap=gap,
                **z,
            )
        )
    output = {
        "q_available": len(signals),
        "annual_available": sum(z["change"] is not None for z in signals),
        "denominator_changes_sign": sum(
            z["fixed"] is not None and z["fixed"] != direction(z["change"])
            for z in signals
        ),
        "rows": rows,
    }
    for period, seq in (("all", windows), ("recent", windows[-70:])):
        output[period] = {
            a: scores([w["cities"][city] for w in seq], a) for a in "APBC"
        }
    for a in "PBC":
        chosen = [r for r in rows if a in r["actions"]]
        gaps = [r["gap"] for r in chosen if r["gap"] is not None]
        info = output[a] = {
            "summary": summarize(chosen, a),
            "newer": summarize([r for r in chosen if r["lead"]], a),
            "older": summarize([r for r in chosen if not r["lead"]], a),
            "matched": len(gaps),
            "gap": mean(gaps) if gaps else None,
        }
        if a == "B" and city == "厦门":
            info["loan"] = {
                str(j): summarize(
                    [r for r in chosen if direction(r["q"]) * r["loan"] == j], a
                )
                for j in (-1, 0, 1)
            }
    return output
