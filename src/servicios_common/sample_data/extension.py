"""Extension tables for the fictional business: suppliers, the product-to-supplier mapping, bank
movements and sales returns.

Each table has its own seeded stream (``random.Random(f"{seed}:<name>")``), so the original tables stay
byte-identical and these new ones are deterministic too. Everything here is invented.

The bank table is built from the other tables so that reconciliation demos have a known answer:

* a deposit for every receivable payment (some customers pay several invoices in one transfer, with a delay of 0-2
  business days), unless the deposit would land after the end date (still "in transit");
* a deposit of the cash sales (customers without credit) per branch and business day;
* a payment to each supplier every month for the cost of what it supplied the month before, plus a transfer fee;
* a monthly account fee;
* a few deliberately odd lines (unidentified deposits, a duplicated charge, a deposit with the wrong amount, an
  unknown charge). ``bank_truth`` says what each line really is. It is an answer key for tests, not for demos.
"""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

import pandas as pd

# id, name, categories it mainly supplies, base lead time in days, payment terms in days
SUPPLIERS = [
    ("S01", "Alimentos Aurora del Bajío", ["Abarrotes"], 4, 30),
    ("S02", "Granos y Más de Occidente", ["Abarrotes"], 6, 30),
    ("S03", "Química Limpia del Centro", ["Limpieza"], 5, 15),
    ("S04", "Higiene Total y Asociados", ["Limpieza"], 7, 30),
    ("S05", "Bebidas Cumbre", ["Bebidas"], 3, 15),
    ("S06", "Papelera Los Reyes", ["Papelería"], 8, 30),
    ("S07", "Ferretera Montaña", ["Ferretería"], 10, 30),
    ("S08", "Mayorista Surtido Nacional", ["Abarrotes", "Limpieza", "Bebidas", "Papelería", "Ferretería"], 12, 45),
]
GENERAL_SUPPLIER = "S08"

SPEI_FEE = 6.96          # fee per outgoing transfer, with VAT
ACCOUNT_FEE = 406.00     # monthly account fee, with VAT
RETURN_RATE = 0.03
RETURN_REASONS = ["Producto dañado", "Error en el pedido", "Producto caducado", "El cliente se arrepintió"]

BANK_COLUMNS = ["movement_id", "date", "description", "deposit", "withdrawal", "balance"]
TRUTH_COLUMNS = ["movement_id", "kind", "invoice_ids", "customer_id", "supplier_id", "branch_id",
                 "covers_from", "covers_to", "expected_amount", "note"]


def _stream(seed: int, name: str) -> random.Random:
    return random.Random(f"{seed}:{name}")


def _business_day(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _add_business_days(d: date, n: int) -> date:
    d = _business_day(d)
    for _ in range(n):
        d = _business_day(d + timedelta(days=1))
    return d


def _cents(amount: float) -> int:
    return int(round(amount * 100))


# ---------- suppliers ----------

def make_suppliers(seed: int) -> pd.DataFrame:
    rng = _stream(seed, "suppliers")
    rows = []
    for supplier_id, name, _, _, terms in SUPPLIERS:
        slug = "".join(c for c in name.lower() if c.isalnum())[:18]
        rows.append({"supplier_id": supplier_id, "supplier_name": name, "payment_days": terms,
                     "contact_email": f"pedidos@{slug}.example.com", "min_order_amount": float(rng.choice([800, 1500, 2500, 4000]))})
    return pd.DataFrame(rows)


def make_product_suppliers(seed: int, products: pd.DataFrame) -> pd.DataFrame:
    """Every product has one primary supplier; about a third also have an alternate (a bit more expensive)."""
    rng = _stream(seed, "product_suppliers")
    by_category = {}
    for sid, _, cats, _, _ in SUPPLIERS:
        for c in cats:
            if sid != GENERAL_SUPPLIER:
                by_category.setdefault(c, []).append(sid)
    base_lead = {sid: lead for sid, _, _, lead, _ in SUPPLIERS}
    rows = []
    for prod in products.to_dict("records"):
        primary = rng.choice(by_category[prod["category"]])
        pack = rng.choice([6, 12, 24])
        rows.append({"product_id": prod["product_id"], "supplier_id": primary, "is_primary": 1,
                     "lead_days": base_lead[primary] + rng.randint(0, 2), "pack_size": pack,
                     "min_order_qty": pack * rng.choice([1, 2, 4]), "unit_cost": prod["unit_cost"]})
        if rng.random() < 0.35:
            options = [s for s in by_category[prod["category"]] if s != primary] + [GENERAL_SUPPLIER]
            alt = rng.choice(options)
            rows.append({"product_id": prod["product_id"], "supplier_id": alt, "is_primary": 0,
                         "lead_days": base_lead[alt] + rng.randint(0, 3), "pack_size": pack,
                         "min_order_qty": pack * rng.choice([1, 2]),
                         "unit_cost": round(prod["unit_cost"] * (1 + rng.uniform(0.03, 0.08)), 2)})
    return pd.DataFrame(rows)


# ---------- returns ----------

def make_returns(seed: int, end_date: date, sales: pd.DataFrame) -> pd.DataFrame:
    rng = _stream(seed, "returns")
    rows, n = [], 1
    for rec in sales.to_dict("records"):
        roll, delay, qty_back, reason = rng.random(), rng.randint(1, 21), rng.random(), rng.choice(RETURN_REASONS)
        if roll >= RETURN_RATE:
            continue
        day = date.fromisoformat(rec["date"]) + timedelta(days=delay)
        if day > end_date:
            continue
        quantity = min(1 + int(qty_back * rec["quantity"]), rec["quantity"])
        rows.append({
            "return_id": f"R{n:05d}", "date": day.isoformat(), "order_id": rec["order_id"], "line_no": rec["line_no"],
            "product_id": rec["product_id"], "branch_id": rec["branch_id"], "salesperson_id": rec["salesperson_id"],
            "customer_id": rec["customer_id"], "quantity": quantity,
            "amount": round(quantity * rec["unit_price"] * (1 - rec["discount"]), 2), "reason": reason,
        })
        n += 1
    return pd.DataFrame(rows).sort_values(["date", "return_id"]).reset_index(drop=True)


# ---------- bank ----------

def _customer_deposits(rng, end_date, receivables, customers):
    """One deposit per customer transfer; some transfers settle several invoices. Returns (rows, in_transit_invoice_ids)."""
    names = customers.set_index("customer_id")["customer_name"].to_dict()
    paid = receivables[(receivables.paid_amount > 0) & (receivables.paid_date != "")]
    rows, in_transit = [], []
    for customer_id, group in paid.groupby("customer_id", sort=True):
        pays = sorted(group.to_dict("records"), key=lambda r: (r["paid_date"], r["invoice_id"]))
        i = 0
        while i < len(pays):
            batch = [pays[i]]
            first_day = date.fromisoformat(pays[i]["paid_date"])
            if rng.random() < 0.30:
                j = i + 1
                while j < len(pays) and len(batch) < 3 and (date.fromisoformat(pays[j]["paid_date"]) - first_day).days <= 7:
                    batch.append(pays[j])
                    j += 1
            i += len(batch)
            last_day = date.fromisoformat(batch[-1]["paid_date"])
            deposit_day = _add_business_days(last_day, rng.choice([0, 0, 1, 1, 2]))
            ref, trace = rng.randint(1_000_000, 9_999_999), rng.randint(10_000_000, 99_999_999)
            if deposit_day > end_date:
                in_transit.extend(r["invoice_id"] for r in batch)
                continue
            amount = sum(_cents(r["paid_amount"]) for r in batch)
            rows.append({
                "date": deposit_day, "order": 1, "deposit": amount, "withdrawal": 0,
                "description": f"SPEI RECIBIDO {names[customer_id].upper()[:24]} REF {ref} CVE BNET{trace}",
                "kind": "invoice_payment", "invoice_ids": ";".join(r["invoice_id"] for r in batch),
                "customer_id": customer_id, "expected": amount,
                "covers_from": min(r["paid_date"] for r in batch), "covers_to": max(r["paid_date"] for r in batch),
            })
    return rows, in_transit


def _cash_deposits(rng, end_date, sales, customers, branches):
    cash_customers = set(customers[customers.credit_days == 0].customer_id)
    cash = sales[sales.customer_id.isin(cash_customers)]
    branch_names = branches.set_index("branch_id")["branch_name"].to_dict()
    buckets: dict[tuple[str, date], list] = {}
    for rec in cash.to_dict("records"):
        day = date.fromisoformat(rec["date"])
        deposit_day = _add_business_days(day + timedelta(days=1), 0)
        buckets.setdefault((rec["branch_id"], deposit_day), []).append((day, _cents(rec["total"])))
    rows = []
    for (branch_id, deposit_day), items in sorted(buckets.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if deposit_day > end_date:
            continue
        amount = sum(c for _, c in items)
        rows.append({
            "date": deposit_day, "order": 2, "deposit": amount, "withdrawal": 0,
            "description": f"DEPOSITO EFECTIVO SUC {branch_names[branch_id].upper()} FICHA {rng.randint(100000, 999999)}",
            "kind": "cash_sales", "branch_id": branch_id, "expected": amount,
            "covers_from": min(d for d, _ in items).isoformat(), "covers_to": max(d for d, _ in items).isoformat(),
        })
    return rows


def _supplier_payments(rng, start, end_date, sales, products, suppliers, product_suppliers):
    primary = product_suppliers[product_suppliers.is_primary == 1].set_index("product_id")["supplier_id"].to_dict()
    cost = products.set_index("product_id")["unit_cost"].to_dict()
    cogs: dict[tuple[str, str], int] = {}
    for rec in sales.to_dict("records"):
        key = (primary[rec["product_id"]], rec["date"][:7])
        cogs[key] = cogs.get(key, 0) + _cents(rec["quantity"] * cost[rec["product_id"]])
    names = suppliers.set_index("supplier_id")["supplier_name"].to_dict()
    rows = []
    for (supplier_id, month), amount in sorted(cogs.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        year, mon = int(month[:4]), int(month[5:])
        nxt = date(year + (mon == 12), mon % 12 + 1, 1)
        pay_day = _business_day(nxt + timedelta(days=rng.randint(7, 14)))
        if pay_day > end_date:
            continue
        ref = rng.randint(100000, 999999)
        rows.append({
            "date": pay_day, "order": 3, "deposit": 0, "withdrawal": amount,
            "description": f"PAGO A PROVEEDOR {names[supplier_id].upper()[:26]} REF {ref}",
            "kind": "supplier_payment", "supplier_id": supplier_id, "expected": amount,
            "covers_from": f"{month}-01", "covers_to": f"{month}-28",
        })
        rows.append({"date": pay_day, "order": 4, "deposit": 0, "withdrawal": _cents(SPEI_FEE),
                     "description": "COMISION SPEI ENVIADO", "kind": "bank_fee", "supplier_id": supplier_id,
                     "expected": _cents(SPEI_FEE), "note": "transfer fee"})
    return rows


def _account_fees(start, end_date):
    rows, day = [], date(start.year, start.month, 1)
    while day <= end_date:
        nxt = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
        fee_day = nxt - timedelta(days=1)
        while fee_day.weekday() >= 5:
            fee_day -= timedelta(days=1)
        if start <= fee_day <= end_date:
            rows.append({"date": fee_day, "order": 5, "deposit": 0, "withdrawal": _cents(ACCOUNT_FEE),
                         "description": "COMISION MANEJO DE CUENTA", "kind": "bank_fee", "expected": _cents(ACCOUNT_FEE),
                         "note": "monthly account fee"})
        day = nxt
    return rows


def _odd_lines(rng, start, end_date, rows):
    """Deliberate oddities, applied on top of the regular lines. Mutates ``rows`` and returns the extra lines."""
    extra = []
    span = (end_date - start).days
    for amount in (1250.00, 3480.50, 9120.00):
        day = _business_day(start + timedelta(days=rng.randint(span // 6, span - 15)))
        extra.append({"date": day, "order": 1, "deposit": _cents(amount), "withdrawal": 0,
                      "description": f"SPEI RECIBIDO PERSONA NO IDENTIFICADA REF {rng.randint(1_000_000, 9_999_999)}",
                      "kind": "unmatched_deposit", "expected": 0, "note": "no invoice or sale explains this deposit"})
    # a supplier payment charged twice the next business day
    payments = [r for r in rows if r["kind"] == "supplier_payment"]
    original = payments[len(payments) // 2]
    extra.append({**original, "date": _add_business_days(original["date"], 1), "kind": "duplicate_charge",
                  "expected": 0, "note": "repeats an earlier supplier payment"})
    # one customer deposit that arrived short
    singles = [r for r in rows if r["kind"] == "invoice_payment" and ";" not in r["invoice_ids"] and r["deposit"] > 100_000]
    short = singles[len(singles) // 3]
    short["deposit"] -= 15_000
    short["kind"] = "amount_mismatch"
    short["note"] = "the customer paid 150.00 less than the invoice payment recorded in the books"
    # an unknown charge
    day = _business_day(start + timedelta(days=rng.randint(span // 3, span - 20)))
    extra.append({"date": day, "order": 3, "deposit": 0, "withdrawal": _cents(899.00),
                  "description": f"CARGO NO RECONOCIDO COMERCIO EN LINEA REF {rng.randint(100000, 999999)}",
                  "kind": "unmatched_withdrawal", "expected": 0, "note": "no supplier or fee explains this charge"})
    return extra


def make_bank(seed: int, end_date: date, days: int, sales, receivables, customers, branches, products,
              suppliers, product_suppliers):
    """Returns (bank_movements, bank_truth, opening_balance, in_transit_invoice_ids)."""
    start = end_date - timedelta(days=days - 1)
    rng = _stream(seed, "bank")
    deposits, in_transit = _customer_deposits(rng, end_date, receivables, customers)
    rows = deposits + _cash_deposits(rng, end_date, sales, customers, branches)
    rows += _supplier_payments(rng, start, end_date, sales, products, suppliers, product_suppliers)
    rows += _account_fees(start, end_date)
    rows += _odd_lines(rng, start, end_date, rows)
    rows.sort(key=lambda r: (r["date"], r["order"], r["description"], r["deposit"], r["withdrawal"]))

    delta = [r["deposit"] - r["withdrawal"] for r in rows]
    running, low = 0, 0
    for d in delta:
        running += d
        low = min(low, running)
    opening = max(10_000_000, math.ceil((5_000_000 - low) / 1_000_000) * 1_000_000)   # cents: at least 50,000.00 always left

    bank, truth, balance = [], [], opening
    for n, r in enumerate(rows, start=1):
        balance += r["deposit"] - r["withdrawal"]
        movement_id = f"M{n:06d}"
        bank.append({"movement_id": movement_id, "date": r["date"].isoformat(), "description": r["description"],
                     "deposit": r["deposit"] / 100, "withdrawal": r["withdrawal"] / 100, "balance": balance / 100})
        truth.append({"movement_id": movement_id, "kind": r["kind"], "invoice_ids": r.get("invoice_ids", ""),
                      "customer_id": r.get("customer_id", ""), "supplier_id": r.get("supplier_id", ""),
                      "branch_id": r.get("branch_id", ""), "covers_from": r.get("covers_from", ""),
                      "covers_to": r.get("covers_to", ""), "expected_amount": r["expected"] / 100,
                      "note": r.get("note", "")})
    return (pd.DataFrame(bank, columns=BANK_COLUMNS), pd.DataFrame(truth, columns=TRUTH_COLUMNS),
            opening / 100, sorted(in_transit))
