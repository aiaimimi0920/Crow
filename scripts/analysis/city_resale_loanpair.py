"""Match current city and benchmark releases before applying the price gate."""

import csv
from collections import Counter
from datetime import date, datetime

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_cashgeo import CITIES, REGION
from .city_resale_cashplace import action, price_window
from .city_resale_cashshift import weaker
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_loanpair_source import (
    DETAIL,
    FIELDS,
    OUTPUT,
    TOWNS,
    VALUES,
    expected,
    reconcile,
)
from .city_resale_yearmean import update
from .run_city_regime import _verified

DIGEST = "4bdd23417ca64cde3d0ae0967005dc4fab4803580ae9c8e6db6aa13014e117b3"


def read(raw):
    rows = csv.DictReader(raw.decode().splitlines(), strict=True)
    if tuple(rows.fieldnames or ()) != FIELDS:
        raise ValueError("unexpected loan fields")
    books: dict[str, dict] = {p: {} for p in (*TOWNS, *CITIES)}
    for r in rows:
        k = r["area"]
        m = date.fromisoformat(r["month"] + "-01")
        days = [
            date.fromisoformat(r[f])
            for f in ("listed", "dated", "link_day", "metadata_day")
            if r[f]
        ]
        taken = datetime.fromisoformat(r["taken"])
        if (
            None in r
            or m in books[k]
            or str(max(days)) != r["available"]
            or r["listed"][:7] <= r["month"]
            or taken.tzinfo is None
            or max(days) >= taken.date()
        ):
            raise ValueError("invalid or duplicate loan release")
        if r["status"] == "ok":
            fields = VALUES if k in DETAIL else VALUES[:3]
            vals = [int(r[f]) for f in fields]
            reconcile(vals)
            if any(r[f] for f in VALUES if f not in fields):
                raise ValueError("unavailable detail")
            r.update(zip(fields, vals, strict=True))
        elif k != "江苏" or r["status"] != "calendar" or any(r[f] for f in VALUES):
            raise ValueError("unexpected bad report")
        books[k][m] = r
    if any(b.keys() != expected(k) for k, b in books.items()):
        raise ValueError("missing loan month")
    return books


def load():
    return read(_verified(ROOT / OUTPUT, DIGEST))


def momentum(rows, key):
    a, b, c, d = (rows[j][key] for j in (0, 3, 12, 15))
    return (a - b) - (c - d)


def relative(city, province, key):
    a, b = city[0][key], city[3][key]
    x, y = province[0][key], province[3][key]
    return (a + 5) * (y + 5) < (b - 5) * (x - 5)


def snapshot(t, at, province, city=None):
    books = [province] if city is None else [province, city]
    for lag in (1, 2):
        end = add_months(t, -lag)
        if all(end in b and b[end]["available"] < at for b in books):
            break
    else:
        return {"state": "unpublished"}
    info = {"month": str(end)[:7]}
    dates = [add_months(end, -i) for i in range(16)]
    if any(dates[-1] < date(y, 1, 1) <= end for y in (2023, 2025)):
        return dict(info, state="break")
    if any(m not in b or b[m]["available"] >= at for m in dates for b in books):
        return dict(info, state="gap")
    if any(b[m]["status"] != "ok" for m in dates for b in books):
        return dict(info, state="invalid")
    prov = [province[m] for m in dates]
    out = dict(
        info,
        state="ok",
        last_day=max(b[m]["available"] for m in dates for b in books),
        province_flow=momentum(prov, "long"),
    )
    if city is not None:
        local = [city[m] for m in dates]
        out.update(
            city_flow=momentum(local, "long"), relative=relative(local, prov, "long")
        )
        if local[0].get("consumer"):
            out.update(
                consumer_flow=momentum(local, "consumer"),
                consumer_relative=relative(local, prov, "consumer"),
            )
    return out


def choices(local, pair, province):
    if not local:
        return ""
    actions = ""
    if pair.get("state") == "ok":
        if pair["city_flow"] < -20:
            actions += "PB" if pair["relative"] else "B"
        if pair["province_flow"] < -20:
            actions += "C"
        if pair.get("consumer_relative") and pair["consumer_flow"] < -20:
            actions += "D"
    if province["state"] == "ok" and province["province_flow"] < -20:
        actions += "S"
    return actions


def replay(seq, cal, prices, books, lag):
    tape = []
    for w in seq:
        end = history(cal, w, lag)[-1]
        t = date.fromisoformat(w["origin"]).replace(day=1)
        at = w["issued_on"]
        months = [add_months(end, i) for i in range(-5, 1)]
        sheet = prices[w["reference_month"]]
        if sheet["public_by_day"] > at or any(
            str(cal[m][0]) > at for m in months if m in cal
        ):
            raise ValueError("premature price")
        info = {p: snapshot(t, at, books[p]) for p in CITIES}
        info.update({k: snapshot(t, at, books[REGION[k]], books[k]) for k in TOWNS})
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            old = f["A"] != f["J"]
            local = (
                k in REGION
                and not old
                and f["J"] > 0
                and min(sheet["ticks"]["resale"][k][:2]) > 1000
                and price_window(cal, months, k)
                and weaker([cal[m][1][k] for m in months])
            )
            acts = choices(local, info.get(k, {}), info[REGION[k]]) if local else ""
            r = update(c, "PABCD" if old else acts.replace("S", ""))
            if r["forecast_pct"]["A"] != f["A"] or (
                k not in TOWNS and r["forecast_pct"]["P"] != f["A"]
            ):
                raise ValueError("unexpected change outside pair")
            cells[k] = dict(r, loan_actions=acts, price_gate=local)
        tape.append({**w, "cities": cells, "loanpair": info})
    return tape


def audit(seq, cal):
    rows = []
    for w in seq:
        for k, c in w["cities"].items():
            if not c["price_gate"]:
                continue
            p = REGION[k]
            info = w["loanpair"]
            rows.append(
                {
                    **action(w, k, cal),
                    "province": p,
                    "actions": c["loan_actions"],
                    "solo": info[p],
                    "pair": info.get(k, {"state": "outside"}),
                }
            )
    cities = {}
    for k in REGION:
        local = [r for r in rows if r["city"] == k]
        missed = [r for r in local if r["net"] == 1 and "P" not in r["actions"]]
        cities[k] = {
            "gate": len(local),
            "wrong": sum(r["net"] == 1 for r in local),
            "paired_states": dict(Counter(r["pair"]["state"] for r in local)),
            "solo_states": dict(Counter(r["solo"]["state"] for r in local)),
            "missed": [r["origin"] for r in missed] if k in TOWNS else None,
            "arms": {a: stats(local, a) for a in ("PBCDS" if k in TOWNS else "S")},
        }
    return {
        "ledger": rows,
        "cities": cities,
        "arms": {a: stats(rows, a) for a in "PBCDS"},
    }


def stats(rows, a):
    moves = [
        {**r, "month": r["solo" if a == "S" else "pair"]["month"]}
        for r in rows
        if a in r["actions"]
    ]
    return {
        **stress(moves),
        "rescued": sum(r["net"] == 1 for r in moves),
        "lost": sum(r["net"] == -1 for r in moves),
    }
