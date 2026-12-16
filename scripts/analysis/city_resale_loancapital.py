"""Administrative-role split. Do not mix long-term and all-maturity balances."""

import csv
from datetime import date

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from .city_resale_cashgeo import CITIES, REGION
from .city_resale_cashplace import action, price_window
from .city_resale_cashshift import weaker
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_loancapital_source import FIELDS, OUTPUT
from .city_resale_loanpair import load as copies
from .city_resale_loanpair import momentum
from .city_resale_loanpair_source import reconcile
from .city_resale_provinceflow import PROVINCE, read, signal
from .city_resale_yearmean import update
from .run_city_regime import _verified

DIGEST = "71d48d02260c33205c5d3d52a4644eca28480796d20dc510c574241e8a980fd6"
CAPITAL = {
    "江苏": "南京",
    "河北": "石家庄",
    "福建": "福州",
    "浙江": "杭州",
    "湖北": "武汉",
    "湖南": "长沙",
}
AREAS = REGION | PROVINCE
LONG = {*CITIES, "浙江"}


def attach(book, raw):
    rows = csv.DictReader(raw.decode().splitlines(), strict=True)
    if tuple(rows.fieldnames or ()) != FIELDS:
        raise ValueError("unexpected Zhejiang fields")
    pending = set(book)
    for r in rows:
        m = date.fromisoformat(r["month"] + "-01")
        if (
            m not in pending
            or None in r
            or book[m]["file_hash"] != r["file_hash"]
            or book[m]["scope"] != "all"
        ):
            raise ValueError("duplicate or mismatched Zhejiang record")
        pending.remove(m)
        h, s, lng = [int(r[k]) for k in FIELDS[2:]]
        reconcile([h, s, lng])
        if h != book[m]["household"]:
            raise ValueError("different household amount")
        book[m].update(short=s, long=lng)
    if pending:
        raise ValueError("missing Zhejiang maturity")
    return book


def load():
    books = read()
    attach(books["浙江"], _verified(ROOT / OUTPUT, DIGEST))
    for p, b in copies().items():
        if p in CITIES:
            books[p] = {m: dict(r, scope="CNY") for m, r in b.items()}
    return books


def flows(b, p, origin, issued):
    if p in CITIES:
        # PROVINCEFLOW.signal also expects total loan balances. Use the locked
        # LOANPAIR window for these three single-currency, maturity-only ledgers.
        from .city_resale_loanpair import snapshot

        info = snapshot(date.fromisoformat(origin).replace(day=1), issued, b)
    else:
        info = signal(b, origin, issued)
    if info["state"] != "ok":
        return info
    m = date.fromisoformat(info["month"] + "-01")
    rows = [b[add_months(m, -i)] for i in range(16)]
    out = {k: info[k] for k in ("state", "month", "last_day")}
    out["scope"] = rows[0]["scope"]
    out["all_flow"] = momentum(rows, "household")
    if p in LONG:
        out["long_flow"] = momentum(rows, "long")
    return out


def choices(city, gate, data):
    if not gate or data["state"] != "ok":
        return ""
    capital = city == CAPITAL[AREAS[city]]
    long = "P" if capital else "B"
    total = "C" if capital else "D"
    return (long if data.get("long_flow", 0) < -20 else "") + (
        total if data["all_flow"] < -20 else ""
    )


def replay(seq, cal, prices, books, lag):
    tape = []
    for w in seq:
        end = history(cal, w, lag)[-1]
        at = w["issued_on"]
        months = [add_months(end, i) for i in range(-5, 1)]
        sheet = prices[w["reference_month"]]
        if sheet["public_by_day"] > at or any(
            str(cal[m][0]) > at for m in months if m in cal
        ):
            raise ValueError("unavailable price")
        info = {p: flows(b, p, w["origin"], at) for p, b in books.items()}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            old = f["A"] != f["J"]
            gate = (
                k in AREAS
                and not old
                and f["J"] > 0
                and min(sheet["ticks"]["resale"][k][:2]) > 1000
                and price_window(cal, months, k)
                and weaker([cal[m][1][k] for m in months])
            )
            acts = choices(k, gate, info[AREAS[k]]) if gate else ""
            if k in REGION and (
                gate != c["price_gate"]
                or bool(set(acts) & set("PB")) != ("S" in c["loan_actions"])
            ):
                raise ValueError("different three-province benchmark")
            r = update(c, "PABCD" if old else acts)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("different historical candidate")
            cells[k] = dict(r, capital_actions=acts, price_gate=gate)
        tape.append({**w, "cities": cells, "loancapital": info})
    return tape


def summarize(rows, arm):
    moves = [r for r in rows if arm in r["actions"]]
    by_area = {p: sum(r["net"] for r in moves if r["province"] == p) for p in CAPITAL}
    return {
        **stress(moves),
        "rescued": sum(r["net"] == 1 for r in moves),
        "lost": sum(r["net"] == -1 for r in moves),
        "by_area": by_area,
        "drop_best": sum(by_area.values()) - max(0, *by_area.values()),
    }


def audit(tape, cal):
    rows = []
    for w in tape:
        for k, c in w["cities"].items():
            if not c["price_gate"]:
                continue
            p = AREAS[k]
            data = w["loancapital"][p]
            rows.append(
                {
                    **action(w, k, cal),
                    "province": p,
                    "month": data.get("month"),
                    "state": data["state"],
                    "actions": c["capital_actions"],
                }
            )

    def subset(provinces):
        group = [r for r in rows if r["province"] in provinces]
        return {a: summarize(group, a) for a in "PBCD"}

    return {
        "ledger": rows,
        "all": subset(CAPITAL),
        "original": subset(CITIES),
        "zhejiang": subset({"浙江"}),
        "proxy": subset({"湖北", "湖南"}),
    }
