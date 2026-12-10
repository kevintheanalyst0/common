from datetime import date, timedelta

import pandas as pd
import pytest

from servicios_common.sample_data import (
    DEFAULT_END,
    generate,
    read_csv_tables,
    write_csv,
    write_excel,
)


@pytest.fixture(scope="module")
def sample():
    return generate()


def test_same_seed_gives_identical_data(sample):
    again = generate()
    for name, frame in sample.tables().items():
        pd.testing.assert_frame_equal(frame, again.tables()[name])


def test_different_seed_changes_data(sample):
    other = generate(seed=7)
    assert not sample.sales.equals(other.sales)


def test_sales_line_totals_are_consistent(sample):
    sales = sample.sales
    expected = (sales.quantity * sales.unit_price * (1 - sales.discount)).round(2)
    assert (sales.total - expected).abs().max() < 0.011
    assert (sales.quantity > 0).all()
    assert sales.total.gt(0).all()


def test_sales_dates_cover_one_year_ending_at_end_date(sample):
    dates = pd.to_datetime(sample.sales["date"])
    assert dates.max().date() <= DEFAULT_END
    assert dates.min().date() >= DEFAULT_END - timedelta(days=364)
    assert (dates.max() - dates.min()).days >= 360


def test_foreign_keys_resolve(sample):
    assert set(sample.sales.branch_id) <= set(sample.branches.branch_id)
    assert set(sample.sales.customer_id) <= set(sample.customers.customer_id)
    assert set(sample.sales.product_id) <= set(sample.products.product_id)
    assert set(sample.sales.salesperson_id) <= set(sample.salespeople.salesperson_id)
    assert set(sample.receivables.customer_id) <= set(sample.customers.customer_id)
    assert set(sample.inventory.product_id) <= set(sample.products.product_id)


def test_no_duplicate_product_in_one_order(sample):
    assert not sample.sales.duplicated(["order_id", "product_id"]).any()


def test_sales_have_weekly_shape(sample):
    dates = pd.to_datetime(sample.sales["date"])
    per_weekday = sample.sales.groupby(dates.dt.day_of_week)["total"].sum()
    assert per_weekday[6] < per_weekday[0] * 0.4  # Sundays are quiet


def test_zamora_dip_is_present(sample):
    sales = sample.sales
    day = pd.to_datetime(sales["date"])
    zamora = sales[sales.branch_id == "B03"]
    zday = pd.to_datetime(zamora["date"])
    dip = zamora[(zday >= pd.Timestamp(DEFAULT_END - timedelta(days=40)))
                 & (zday <= pd.Timestamp(DEFAULT_END - timedelta(days=33)))]["total"].sum() / 8
    before = zamora[(zday >= pd.Timestamp(DEFAULT_END - timedelta(days=60)))
                    & (zday < pd.Timestamp(DEFAULT_END - timedelta(days=41)))]["total"].sum() / 20
    assert dip < before * 0.85  # the dip week sells clearly less per day than the weeks before it
    assert day.nunique() > 300


def test_targets_exist_for_every_branch_and_month(sample):
    months = sample.sales["date"].str[:7].nunique()
    assert len(sample.targets) == months * len(sample.branches)
    assert (sample.targets.target > 0).all()


def test_inventory_has_some_items_below_reorder_point(sample):
    inv = sample.inventory
    below = (inv.on_hand < inv.reorder_point).sum()
    assert len(inv) == 60 * 4
    assert 0 < below < len(inv) * 0.3
    assert (inv.on_hand >= 0).all()


def test_receivables_are_coherent_and_have_overdue_items(sample):
    rec = sample.receivables
    assert (rec.paid_amount <= rec.amount + 0.01).all()
    assert (pd.to_datetime(rec.due_date) >= pd.to_datetime(rec.issue_date)).all()
    unpaid_overdue = rec[(rec.paid_amount < rec.amount) & (pd.to_datetime(rec.due_date) < pd.Timestamp(DEFAULT_END))]
    assert len(unpaid_overdue) > 20
    ages = (pd.Timestamp(DEFAULT_END) - pd.to_datetime(unpaid_overdue.due_date)).dt.days
    assert (ages > 90).any() and (ages <= 30).any()
    paid = rec[rec.paid_date != ""]
    assert (pd.to_datetime(paid.paid_date) <= pd.Timestamp(DEFAULT_END)).all()


def test_contracts_cover_every_alert_threshold(sample):
    expiry = pd.to_datetime(sample.contracts.expiry_date)
    days_left = (expiry - pd.Timestamp(DEFAULT_END)).dt.days
    for threshold in (60, 30, 15, 7, 0):
        assert (days_left == threshold).any(), f"no contract expires exactly {threshold} days out"
    assert (days_left < 0).any()  # already expired
    assert (days_left > 365).any()  # far in the future


def test_custom_end_date_shifts_contracts():
    other_end = date(2027, 1, 31)
    s = generate(end_date=other_end)
    days_left = (pd.to_datetime(s.contracts.expiry_date) - pd.Timestamp(other_end)).dt.days
    assert days_left.min() == -25


def test_write_and_read_csv_round_trip(sample, tmp_path):
    paths = write_csv(sample, tmp_path)
    assert len(paths) == len(sample.tables())
    loaded = read_csv_tables(tmp_path)
    assert set(loaded) == set(sample.tables())
    assert len(loaded["sales"]) == len(sample.sales)


def test_write_excel_creates_one_sheet_per_table(sample, tmp_path):
    path = write_excel(sample, tmp_path / "sample.xlsx")
    sheets = pd.ExcelFile(path).sheet_names
    assert set(sheets) == set(sample.tables())


def test_committed_sample_matches_generator(sample):
    from pathlib import Path

    committed = Path(__file__).resolve().parents[1] / "data" / "sample"
    if not committed.exists():
        pytest.skip("committed sample not present")
    loaded = read_csv_tables(committed)
    assert len(loaded["sales"]) == len(sample.sales)
    assert round(loaded["sales"]["total"].sum(), 2) == round(sample.sales["total"].sum(), 2)
