"""Tests for the extension tables: suppliers, product-supplier mapping, bank movements, returns."""
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from servicios_common.sample_data import DEFAULT_END, generate, read_csv_tables, write_csv, write_excel_files

ORIGINAL = ["branches", "salespeople", "products", "customers", "sales", "targets", "inventory", "receivables", "contracts"]
COMMITTED = Path(__file__).resolve().parents[1] / "data" / "sample"


@pytest.fixture(scope="module")
def s():
    return generate()


def next_business_day(d):
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


# ---------- the previous sample must not move ----------

def test_original_tables_are_byte_identical_to_the_committed_files(s, tmp_path):
    if not (COMMITTED / "sales.csv").exists():
        pytest.skip("committed sample not present")
    write_csv(s, tmp_path)
    for name in ORIGINAL:
        assert (tmp_path / f"{name}.csv").read_bytes() == (COMMITTED / f"{name}.csv").read_bytes(), f"{name}.csv changed"


def test_extension_is_deterministic_and_seed_dependent(s):
    again = generate()
    for name in ("suppliers", "product_suppliers", "bank_movements", "returns"):
        pd.testing.assert_frame_equal(s.tables()[name], again.tables()[name])
    other = generate(seed=7)
    assert not s.bank_movements.equals(other.bank_movements)


# ---------- suppliers ----------

def test_suppliers_and_mapping_are_consistent(s):
    sup, ps, products = s.suppliers, s.product_suppliers, s.products
    assert sup.supplier_id.is_unique and len(sup) == 8
    assert set(ps.supplier_id) <= set(sup.supplier_id)
    assert set(ps.product_id) == set(products.product_id)
    primary = ps[ps.is_primary == 1]
    assert primary.product_id.is_unique and len(primary) == len(products)
    assert not ps.duplicated(["product_id", "supplier_id"]).any()
    assert (ps.lead_days > 0).all() and (ps.min_order_qty % ps.pack_size == 0).all()
    cost = products.set_index("product_id").unit_cost
    assert (primary.set_index("product_id").unit_cost == cost.loc[primary.product_id].values).all()
    alt = ps[ps.is_primary == 0]
    assert len(alt) > 10
    assert (alt.unit_cost.values > cost.loc[alt.product_id].values).all()


# ---------- bank: arithmetic ----------

def test_bank_balance_runs_continuously_and_stays_positive(s):
    b = s.bank_movements
    delta = (b.deposit - b.withdrawal).round(2)
    assert ((b.deposit > 0) ^ (b.withdrawal > 0)).all(), "a line is either a deposit or a withdrawal"
    expected = (s.bank_opening_balance + delta.cumsum()).round(2)
    assert (b.balance - expected).abs().max() < 0.005
    assert b.balance.min() >= 50_000
    assert b.movement_id.is_unique and b.movement_id.is_monotonic_increasing
    assert b.date.is_monotonic_increasing
    assert b.date.max() <= DEFAULT_END.isoformat()
    assert b.date.min() >= (DEFAULT_END - timedelta(days=364)).isoformat()
    assert len(s.bank_truth) == len(b) and (s.bank_truth.movement_id == b.movement_id).all()


# ---------- bank: coherence with the books ----------

def test_customer_deposits_match_receivable_payments(s):
    rec = s.receivables.set_index("invoice_id")
    truth = s.bank_truth.merge(s.bank_movements, on="movement_id")
    pay = truth[truth.kind.isin(["invoice_payment", "amount_mismatch"])]
    seen = []
    for row in pay.to_dict("records"):
        ids = row["invoice_ids"].split(";")
        seen += ids
        books = round(rec.loc[ids, "paid_amount"].sum(), 2)
        assert abs(row["expected_amount"] - books) < 0.005
        if row["kind"] == "invoice_payment":
            assert abs(row["deposit"] - books) < 0.005
        else:
            assert abs(books - row["deposit"] - 150.00) < 0.005
        assert set(rec.loc[ids, "customer_id"]) == {row["customer_id"]}
        paid_days = pd.to_datetime(rec.loc[ids, "paid_date"])
        delay = (pd.Timestamp(row["date"]) - paid_days.max()).days
        assert 0 <= delay <= 4, f"deposit {delay} days after the last payment"
    assert len(seen) == len(set(seen)), "an invoice is deposited twice"
    paid = set(rec[(rec.paid_amount > 0) & (rec.paid_date != "")].index)
    assert paid - set(seen) == set(s.in_transit_invoices), "paid invoices without a deposit must be exactly the in-transit ones"
    assert 0 < len(s.in_transit_invoices) < 200
    grouped = pay[pay.invoice_ids.str.contains(";")]
    assert len(grouped) > 20, "some transfers settle several invoices"


def test_cash_sales_are_deposited_by_branch_and_business_day(s):
    cash_customers = set(s.customers[s.customers.credit_days == 0].customer_id)
    sales = s.sales[s.sales.customer_id.isin(cash_customers)].copy()
    sales["deposit_day"] = [next_business_day(date.fromisoformat(d) + timedelta(days=1)) for d in sales["date"]]
    sales = sales[sales.deposit_day <= DEFAULT_END]
    expected = sales.groupby([sales.deposit_day.astype(str), "branch_id"]).total.sum().round(2)
    truth = s.bank_truth.merge(s.bank_movements, on="movement_id")
    cash = truth[truth.kind == "cash_sales"]
    actual = cash.groupby(["date", "branch_id"]).deposit.sum().round(2)
    assert len(actual) == len(expected)
    assert (actual - expected.reindex(actual.index)).abs().max() < 0.01
    assert cash.covers_to.max() <= DEFAULT_END.isoformat()


def test_supplier_payments_equal_the_previous_months_cost_and_carry_a_fee(s):
    prim = s.product_suppliers[s.product_suppliers.is_primary == 1].set_index("product_id").supplier_id
    cost = s.products.set_index("product_id").unit_cost
    sales = s.sales
    cogs = (sales.quantity * cost.loc[sales.product_id].values).groupby([prim.loc[sales.product_id].values, sales["date"].str[:7].values]).sum().round(2)
    truth = s.bank_truth.merge(s.bank_movements, on="movement_id")
    pays = truth[truth.kind == "supplier_payment"]
    assert len(pays) > 60
    for row in pays.to_dict("records"):
        month = row["covers_from"][:7]
        assert abs(row["withdrawal"] - cogs[(row["supplier_id"], month)]) < 0.01
        assert pd.Timestamp(row["date"]) > pd.Timestamp(month + "-28")
    fees = truth[(truth.kind == "bank_fee") & (truth.supplier_id != "")]
    assert len(fees) == len(pays) and (fees.withdrawal == 6.96).all()
    monthly = truth[(truth.kind == "bank_fee") & (truth.supplier_id == "")]
    assert (monthly.withdrawal == 406.00).all() and len(monthly) >= 11


def test_the_deliberate_oddities_are_there_and_nothing_else_is_odd(s):
    truth = s.bank_truth.merge(s.bank_movements, on="movement_id")
    counts = truth.kind.value_counts().to_dict()
    assert counts["unmatched_deposit"] == 3 and counts["duplicate_charge"] == 1
    assert counts["amount_mismatch"] == 1 and counts["unmatched_withdrawal"] == 1
    dup = truth[truth.kind == "duplicate_charge"].iloc[0]
    twin = truth[(truth.kind == "supplier_payment") & (truth.description == dup.description) & (truth.withdrawal == dup.withdrawal)]
    assert len(twin) == 1 and twin.iloc[0].date < dup.date
    regular = truth[truth.kind.isin(["invoice_payment", "cash_sales", "supplier_payment", "bank_fee"])]
    amounts = regular.deposit.where(regular.deposit > 0, regular.withdrawal)
    assert (amounts - regular.expected_amount).abs().max() < 0.005
    odd = truth[truth.kind.isin(["unmatched_deposit", "unmatched_withdrawal", "duplicate_charge"])]
    assert (odd.expected_amount == 0).all()


# ---------- returns ----------

def test_returns_point_to_real_sales_lines(s):
    r = s.returns
    assert r.return_id.is_unique and not r.duplicated(["order_id", "line_no"]).any()
    merged = r.merge(s.sales, on=["order_id", "line_no"], suffixes=("", "_sale"), validate="one_to_one")
    assert len(merged) == len(r)
    assert (merged.quantity <= merged.quantity_sale).all() and (merged.quantity >= 1).all()
    assert (merged.product_id == merged.product_id_sale).all() and (merged.customer_id == merged.customer_id_sale).all()
    assert (merged.salesperson_id == merged.salesperson_id_sale).all() and (merged.branch_id == merged.branch_id_sale).all()
    expected = (merged.quantity * merged.unit_price * (1 - merged.discount)).round(2)
    assert (merged.amount - expected).abs().max() < 0.011
    days = (pd.to_datetime(merged["date"]) - pd.to_datetime(merged["date_sale"])).dt.days
    assert days.between(1, 21).all() and merged["date"].max() <= DEFAULT_END.isoformat()
    assert 0.02 < len(r) / len(s.sales) < 0.04
    assert r.date.is_monotonic_increasing


# ---------- files ----------

def test_write_csv_puts_the_answer_key_in_its_own_folder(s, tmp_path):
    paths = write_csv(s, tmp_path)
    assert len(paths) == len(s.tables())
    assert (tmp_path / "answers" / "bank_truth.csv").exists()
    assert "bank_truth" not in read_csv_tables(tmp_path)
    assert {"suppliers", "product_suppliers", "bank_movements", "returns"} <= set(read_csv_tables(tmp_path))


def test_excel_files_one_per_table_and_selectable(s, tmp_path):
    paths = write_excel_files(s, tmp_path, names=["bank_movements", "returns"])
    assert sorted(p.stem for p in paths) == ["bank_movements", "returns"]
    back = pd.read_excel(tmp_path / "bank_movements.xlsx")
    assert len(back) == len(s.bank_movements) and list(back.columns) == list(s.bank_movements.columns)
    assert len(write_excel_files(s, tmp_path / "all")) == len(s.tables())


def test_committed_sample_has_the_new_tables(s):
    if not (COMMITTED / "bank_movements.csv").exists():
        pytest.skip("committed sample not regenerated yet")
    loaded = read_csv_tables(COMMITTED)
    for name in ("suppliers", "product_suppliers", "bank_movements", "returns"):
        assert len(loaded[name]) == len(s.tables()[name])
    assert round(loaded["bank_movements"]["deposit"].sum(), 2) == round(s.bank_movements.deposit.sum(), 2)


def test_other_end_date_still_gives_a_coherent_bank():
    other = generate(end_date=date(2027, 1, 31))
    b = other.bank_movements
    assert ((b.balance - (other.bank_opening_balance + (b.deposit - b.withdrawal).cumsum())).abs().max()) < 0.005
    assert b.date.max() <= "2027-01-31" and b.balance.min() >= 50_000
