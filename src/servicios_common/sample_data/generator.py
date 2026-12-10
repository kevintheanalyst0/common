"""Seeded generator for one fictional business.

The same ``seed`` and ``end_date`` always produce the same data, so tests and demos are stable.
Everything here is invented: names, amounts and dates. No real client data is ever used.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import extension as ext

DEFAULT_SEED = 42
DEFAULT_END = date(2026, 11, 15)
BUSINESS_NAME = "Distribuidora Valle Verde (ficticia)"
DAYS = 365

# id, name, relative size
BRANCHES = [
    ("B01", "Morelia Centro", 1.9),
    ("B02", "Uruapan", 1.2),
    ("B03", "Zamora", 0.9),
    ("B04", "Pátzcuaro", 0.6),
]

# category -> (stems, cost range, quantity range)
CATEGORIES = {
    "Abarrotes": (
        ["Arroz 1 kg", "Frijol 1 kg", "Aceite 1 L", "Azúcar 2 kg", "Harina 1 kg", "Sal 1 kg",
         "Pasta 200 g", "Atún en lata", "Café soluble 200 g", "Galletas surtidas", "Lentejas 500 g", "Avena 400 g"],
        (12.0, 70.0), (6, 48),
    ),
    "Limpieza": (
        ["Detergente 1 kg", "Cloro 1 L", "Suavizante 850 ml", "Jabón de barra", "Limpiador multiusos",
         "Desengrasante", "Papel higiénico 12 pzas", "Servilletas 200 pzas", "Bolsas de basura", "Esponjas 3 pzas",
         "Trapeador", "Escoba"],
        (10.0, 95.0), (4, 36),
    ),
    "Bebidas": (
        ["Refresco cola 2 L", "Agua 1.5 L", "Jugo de naranja 1 L", "Té helado 600 ml", "Energizante 473 ml",
         "Agua mineral 600 ml", "Leche entera 1 L", "Leche deslactosada 1 L", "Bebida isotónica 600 ml",
         "Café listo 250 ml", "Yogurt bebible 1 L", "Jugo de manzana 1 L"],
        (8.0, 40.0), (12, 96),
    ),
    "Papelería": (
        ["Cuaderno profesional", "Lápiz HB caja", "Bolígrafo azul caja", "Marcatextos 4 pzas", "Folder carta paquete",
         "Hojas blancas 500", "Pegamento 120 g", "Tijeras escolares", "Calculadora básica", "Cinta adhesiva",
         "Engrapadora", "Sobres paquete"],
        (6.0, 120.0), (3, 30),
    ),
    "Ferretería": (
        ["Martillo", "Desarmador set", "Pinzas universales", "Cinta métrica 5 m", "Clavos 1 kg", "Tornillos caja",
         "Foco LED 9 W", "Extensión eléctrica 5 m", "Candado 40 mm", "Brocha 3 in", "Pintura blanca 4 L",
         "Guantes de trabajo"],
        (15.0, 260.0), (2, 20),
    ),
}

# month -> seasonal factor for each category (index 0 = January)
CATEGORY_SEASON = {
    "Abarrotes": [0.95, 0.9, 0.95, 1.0, 1.0, 1.0, 0.95, 1.0, 1.0, 1.05, 1.1, 1.3],
    "Limpieza": [1.0, 0.95, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.05, 1.1],
    "Bebidas": [0.85, 0.9, 1.0, 1.15, 1.3, 1.25, 1.1, 1.0, 0.95, 0.95, 0.9, 1.0],
    "Papelería": [1.0, 0.8, 0.8, 0.8, 0.8, 0.9, 1.1, 1.8, 1.4, 0.9, 0.8, 0.7],
    "Ferretería": [1.0, 1.0, 1.05, 1.05, 1.0, 1.0, 1.0, 1.0, 1.0, 1.05, 1.1, 1.15],
}
MONTH_FACTOR = [0.92, 0.9, 0.95, 1.0, 1.05, 1.0, 0.95, 1.1, 1.0, 1.0, 1.1, 1.25]
WEEKDAY_FACTOR = [1.0, 1.0, 1.0, 1.0, 1.05, 0.8, 0.15]  # Monday..Sunday

FIRST_NAMES = ["Ana", "Luis", "María", "Carlos", "Elena", "Jorge", "Sofía", "Miguel", "Laura", "Pedro",
               "Rosa", "Andrés", "Lucía", "Hugo", "Paola", "Ricardo", "Daniela", "Iván", "Carmen", "Raúl"]
SURNAMES = ["Hernández", "García", "Martínez", "López", "González", "Pérez", "Sánchez", "Ramírez", "Torres",
            "Flores", "Rivera", "Gómez", "Díaz", "Cruz", "Morales", "Ortiz", "Reyes", "Gutiérrez", "Ruiz", "Mendoza",
            "Vargas", "Castro", "Aguilar", "Medina", "Guzmán", "Romero", "Jiménez", "Navarro", "Salazar", "Ríos"]

CUSTOMER_TYPES = [
    ("Abarrotes {s}", ["Abarrotes", "Bebidas", "Limpieza"]),
    ("Tienda {s}", ["Abarrotes", "Bebidas"]),
    ("Súper {s}", ["Abarrotes", "Limpieza", "Bebidas"]),
    ("Papelería {s}", ["Papelería"]),
    ("Ferretería {s}", ["Ferretería", "Limpieza"]),
    ("Comercial {s}", ["Abarrotes", "Limpieza", "Papelería", "Ferretería"]),
    ("Miscelánea {s}", ["Abarrotes", "Bebidas", "Papelería"]),
]

CONTRACT_KINDS = {
    "Arrendamiento": ["Inmobiliaria Plaza Norte", "Bodegas del Bajío", "Locales Centro Histórico"],
    "Seguro": ["Aseguradora Horizonte", "Seguros del Pacífico", "Protección Total"],
    "Permiso": ["Protección Civil municipal", "Licencia de funcionamiento", "Uso de suelo"],
    "Licencia de software": ["Suite contable", "Sistema de inventarios", "Antivirus corporativo"],
    "Certificación": ["Certificación de calidad", "Sanidad de almacén", "Capacitación obligatoria"],
    "Servicio": ["Mantenimiento de montacargas", "Fumigación", "Vigilancia", "Internet empresarial"],
}
# Expiry offsets in days from end_date; they cover every alert threshold used by the demos.
CONTRACT_OFFSETS = [-25, -5, 0, 2, 7, 9, 15, 18, 30, 33, 45, 60, 61, 75, 90, 120, 150, 180,
                    210, 240, 270, 300, 330, 365, 400, 430]


@dataclass
class SampleData:
    business_name: str
    seed: int
    end_date: date
    branches: pd.DataFrame
    salespeople: pd.DataFrame
    products: pd.DataFrame
    customers: pd.DataFrame
    sales: pd.DataFrame
    targets: pd.DataFrame
    inventory: pd.DataFrame
    receivables: pd.DataFrame
    contracts: pd.DataFrame
    # Extension tables (own random streams; see extension.py)
    suppliers: pd.DataFrame
    product_suppliers: pd.DataFrame
    bank_movements: pd.DataFrame
    returns: pd.DataFrame
    bank_truth: pd.DataFrame  # answer key for the bank table: for tests, not for demos (written to answers/)
    bank_opening_balance: float
    in_transit_invoices: list = field(default_factory=list)  # paid in the books, deposit not yet in the bank

    def tables(self) -> dict[str, pd.DataFrame]:
        return {
            "branches": self.branches, "salespeople": self.salespeople, "products": self.products,
            "customers": self.customers, "sales": self.sales, "targets": self.targets,
            "inventory": self.inventory, "receivables": self.receivables, "contracts": self.contracts,
            "suppliers": self.suppliers, "product_suppliers": self.product_suppliers,
            "bank_movements": self.bank_movements, "returns": self.returns,
        }

    def answer_keys(self) -> dict[str, pd.DataFrame]:
        return {"bank_truth": self.bank_truth}


def _person(rng: random.Random) -> str:
    return f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)} {rng.choice(SURNAMES)}"


def _make_branches() -> pd.DataFrame:
    return pd.DataFrame([{"branch_id": b, "branch_name": n, "size_weight": w} for b, n, w in BRANCHES])


def _make_salespeople(rng: random.Random) -> pd.DataFrame:
    rows, n = [], 1
    for branch_id, _, weight in BRANCHES:
        for _ in range(3):
            rows.append({"salesperson_id": f"V{n:02d}", "salesperson_name": _person(rng), "branch_id": branch_id})
            n += 1
    return pd.DataFrame(rows)


def _make_products(rng: random.Random) -> pd.DataFrame:
    rows, n = [], 1
    for category, (stems, (lo, hi), _) in CATEGORIES.items():
        for stem in stems:
            cost = round(rng.uniform(lo, hi), 2)
            price = round(cost * (1 + rng.uniform(0.18, 0.45)), 2)
            rows.append({"product_id": f"P{n:03d}", "product_name": stem, "category": category,
                         "unit_cost": cost, "unit_price": price})
            n += 1
    return pd.DataFrame(rows)


def _make_customers(rng: random.Random, count: int = 150) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    weights = [w for _, _, w in BRANCHES]
    rows, prefs = [], {}
    for n in range(1, count + 1):
        template, categories = rng.choice(CUSTOMER_TYPES)
        branch_id = rng.choices([b for b, _, _ in BRANCHES], weights=weights)[0]
        terms = rng.choices([0, 15, 30, 45], weights=[3, 2, 4, 1])[0]
        customer_id = f"C{n:03d}"
        prefs[customer_id] = categories
        rows.append({
            "customer_id": customer_id,
            "customer_name": template.format(s=rng.choice(SURNAMES)),
            "branch_id": branch_id,
            "credit_days": terms,
            "credit_limit": 0 if terms == 0 else rng.choice([15000, 30000, 50000, 80000]),
        })
    return pd.DataFrame(rows), prefs


def _expected_orders(branch_weight: float, day: date, day_index: int) -> float:
    trend = 1.0 + 0.08 * (day_index / DAYS)
    return branch_weight * 2.7 * MONTH_FACTOR[day.month - 1] * WEEKDAY_FACTOR[day.weekday()] * trend


def _make_sales(rng, end_date, branches_df, salespeople, products, customers, prefs) -> pd.DataFrame:
    start = end_date - timedelta(days=DAYS - 1)
    by_category = {c: products[products.category == c].to_dict("records") for c in CATEGORIES}
    sellers = {b: salespeople[salespeople.branch_id == b].salesperson_id.tolist() for b, _, _ in BRANCHES}
    buyers = {b: customers[customers.branch_id == b].customer_id.tolist() for b, _, _ in BRANCHES}
    # A documented dip: Zamora loses about a third of its sales during these days (used by anomaly demos).
    dip_start, dip_end = end_date - timedelta(days=40), end_date - timedelta(days=33)

    rows, order_n = [], 1
    for day_index in range(DAYS):
        day = start + timedelta(days=day_index)
        for branch_id, _, weight in BRANCHES:
            expected = _expected_orders(weight, day, day_index)
            if branch_id == "B03" and dip_start <= day <= dip_end:
                expected *= 0.65
            n_orders = max(0, round(rng.gauss(expected, math.sqrt(max(expected, 0.01)))))
            for _ in range(n_orders):
                customer_id = rng.choice(buyers[branch_id])
                salesperson_id = rng.choice(sellers[branch_id])
                n_lines = 1 + (rng.random() < 0.65) + (rng.random() < 0.35) + (rng.random() < 0.15)
                order_id = f"O{order_n:06d}"
                order_n += 1
                chosen = set()
                for line_no in range(1, n_lines + 1):
                    if rng.random() < 0.6:
                        category = rng.choice(prefs[customer_id])
                    else:
                        category = rng.choices(
                            list(CATEGORIES), weights=[CATEGORY_SEASON[c][day.month - 1] for c in CATEGORIES])[0]
                    product = rng.choice(by_category[category])
                    if product["product_id"] in chosen:
                        continue
                    chosen.add(product["product_id"])
                    qty_lo, qty_hi = CATEGORIES[category][2]
                    qty = rng.randint(qty_lo, qty_hi)
                    discount = rng.choices([0.0, 0.03, 0.05, 0.10], weights=[70, 15, 10, 5])[0]
                    unit_price = product["unit_price"]
                    rows.append({
                        "order_id": order_id, "line_no": line_no, "date": day.isoformat(),
                        "branch_id": branch_id, "salesperson_id": salesperson_id, "customer_id": customer_id,
                        "product_id": product["product_id"], "quantity": qty, "unit_price": unit_price,
                        "discount": discount, "total": round(qty * unit_price * (1 - discount), 2),
                    })
    return pd.DataFrame(rows)


def _make_targets(rng: random.Random, sales: pd.DataFrame) -> pd.DataFrame:
    monthly = (sales.assign(month=sales["date"].str[:7]).groupby(["branch_id", "month"])["total"].sum().reset_index())
    rows = []
    for rec in monthly.to_dict("records"):
        target = round(rec["total"] * rng.uniform(0.92, 1.10) / 1000) * 1000
        rows.append({"branch_id": rec["branch_id"], "month": rec["month"], "target": float(target)})
    return pd.DataFrame(rows)


def _make_inventory(rng, end_date, sales, products) -> pd.DataFrame:
    window_start = (end_date - timedelta(days=90)).isoformat()
    recent = sales[sales["date"] >= window_start]
    weekly = recent.groupby(["branch_id", "product_id"])["quantity"].sum() / (90 / 7)
    rows = []
    for branch_id, _, _ in BRANCHES:
        for product in products.to_dict("records"):
            avg_week = float(weekly.get((branch_id, product["product_id"]), 0.0))
            reorder = max(5, math.ceil(avg_week * 1.5))
            if rng.random() < 0.12:
                on_hand = rng.randint(0, max(reorder - 1, 0))
            else:
                on_hand = rng.randint(reorder, reorder * 4)
            rows.append({
                "branch_id": branch_id, "product_id": product["product_id"], "on_hand": on_hand,
                "reorder_point": reorder, "unit_cost": product["unit_cost"],
                "last_movement": (end_date - timedelta(days=rng.randint(0, 30))).isoformat(),
            })
    return pd.DataFrame(rows)


def _make_receivables(rng, end_date, sales, customers) -> pd.DataFrame:
    terms = customers.set_index("customer_id")["credit_days"].to_dict()
    orders = sales.groupby("order_id").agg(date=("date", "first"), customer_id=("customer_id", "first"),
                                           amount=("total", "sum")).reset_index()
    rows, n = [], 1
    for rec in orders.to_dict("records"):
        credit_days = terms[rec["customer_id"]]
        if credit_days == 0:
            continue
        issue = date.fromisoformat(rec["date"])
        due = issue + timedelta(days=credit_days)
        amount = round(rec["amount"], 2)
        paid_amount, paid_date = 0.0, ""
        if due < end_date - timedelta(days=10):
            roll = rng.random()
            if roll < 0.92:
                paid_amount = amount
                paid_date = min(due + timedelta(days=rng.randint(-8, 20)), end_date).isoformat()
            elif roll < 0.97:
                paid_amount = round(amount * rng.choice([0.3, 0.5, 0.7]), 2)
                paid_date = min(due + timedelta(days=rng.randint(0, 25)), end_date).isoformat()
        elif rng.random() < 0.35:
            paid_amount = amount
            paid_date = min(issue + timedelta(days=rng.randint(1, credit_days)), end_date).isoformat()
        rows.append({
            "invoice_id": f"F{n:06d}", "order_id": rec["order_id"], "customer_id": rec["customer_id"],
            "issue_date": issue.isoformat(), "due_date": due.isoformat(), "amount": amount,
            "paid_amount": paid_amount, "paid_date": paid_date,
        })
        n += 1
    return pd.DataFrame(rows)


def _make_contracts(rng: random.Random, end_date: date) -> pd.DataFrame:
    kinds = list(CONTRACT_KINDS)
    rows = []
    for n, offset in enumerate(CONTRACT_OFFSETS, start=1):
        kind = kinds[(n - 1) % len(kinds)]
        counterparty = rng.choice(CONTRACT_KINDS[kind])
        expiry = end_date + timedelta(days=offset)
        start = expiry - timedelta(days=rng.choice([180, 365, 365, 730]))
        rows.append({
            "contract_id": f"K{n:03d}", "kind": kind, "counterparty": counterparty,
            "owner": _person(rng), "start_date": start.isoformat(), "expiry_date": expiry.isoformat(),
            "monthly_cost": float(rng.choice([0, 450, 1200, 2500, 4800, 9500, 18000])),
        })
    return pd.DataFrame(rows)


def generate(seed: int = DEFAULT_SEED, end_date: date = DEFAULT_END) -> SampleData:
    """Generate the whole fictional business. Deterministic for a given seed and end date."""
    rng = random.Random(seed)
    branches = _make_branches()
    salespeople = _make_salespeople(rng)
    products = _make_products(rng)
    customers, prefs = _make_customers(rng)
    sales = _make_sales(rng, end_date, branches, salespeople, products, customers, prefs)
    targets = _make_targets(rng, sales)
    inventory = _make_inventory(rng, end_date, sales, products)
    receivables = _make_receivables(rng, end_date, sales, customers)
    contracts = _make_contracts(rng, end_date)
    # extension tables: independent streams, built only from the tables above
    suppliers = ext.make_suppliers(seed)
    product_suppliers = ext.make_product_suppliers(seed, products)
    returns = ext.make_returns(seed, end_date, sales)
    bank, truth, opening, in_transit = ext.make_bank(
        seed, end_date, DAYS, sales, receivables, customers, branches, products, suppliers, product_suppliers)
    return SampleData(BUSINESS_NAME, seed, end_date, branches, salespeople, products, customers, sales,
                      targets, inventory, receivables, contracts, suppliers, product_suppliers, bank, returns,
                      truth, opening, in_transit)


def write_csv(sample: SampleData, out_dir: Path) -> list[Path]:
    """Write every table as UTF-8 CSV and return the written paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, frame in sample.tables().items():
        path = out_dir / f"{name}.csv"
        frame.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")
        paths.append(path)
    answers = out_dir / "answers"
    answers.mkdir(exist_ok=True)
    for name, frame in sample.answer_keys().items():
        frame.to_csv(answers / f"{name}.csv", index=False, encoding="utf-8", lineterminator="\n")
    return paths


def write_excel_files(sample: SampleData, out_dir: Path, names: list[str] | None = None) -> list[Path]:
    """Write each table as its own Excel file (clients bring Excel). ``names`` limits which tables."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, frame in sample.tables().items():
        if names is not None and name not in names:
            continue
        path = out_dir / f"{name}.xlsx"
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            frame.to_excel(writer, sheet_name=name[:31], index=False)
        paths.append(path)
    return paths


def write_excel(sample: SampleData, path: Path) -> Path:
    """Write every table as a sheet of one Excel workbook."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in sample.tables().items():
            frame.to_excel(writer, sheet_name=name[:31], index=False)
    return path


def read_csv_tables(directory: Path) -> dict[str, pd.DataFrame]:
    """Load the tables written by :func:`write_csv` (dates stay ISO strings)."""
    directory = Path(directory)
    return {p.stem: pd.read_csv(p, keep_default_na=False) for p in sorted(directory.glob("*.csv"))}
