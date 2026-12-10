# servicios-common

Shared building blocks for the Cuadra automation demos. Every demo imports from here instead of
copying code. Zero cost, no paid services, no real data.

| Module | What it does |
|---|---|
| `servicios_common.mailer` | Build and send HTML emails with attachments (SMTP). Dry-run writes `.eml` files. |
| `servicios_common.alerts` | Optional push alerts through a self-hosted ntfy server, used while recording demos. Not a delivery channel: warnings go by email. Dry-run writes JSON files. |
| `servicios_common.sample_data` | Seeded generator of one fictional business (sales, inventory, receivables, contracts, suppliers, bank movements, returns). |

## Setup

```bash
python3 -m venv ~/.venvs/servicios
~/.venvs/servicios/bin/pip install pandas openpyxl pytest
~/.venvs/servicios/bin/pip install -e .
~/.venvs/servicios/bin/python -m pytest
```

Tests run offline: nothing is sent and no network is used.

## Safety rules

- **Dry-run is the default** for mail and push. Live sending needs `live=True`.
- A live email only goes to the addresses in `MAIL_TO_DEMO` (the developer's own), unless
  `allow_third_parties=True` is passed explicitly. Demos never contact real third parties.
- Credentials come from environment variables (copy `.env.example` to `.env`; `.env` is git-ignored).
- Warnings go by email through `mailer`. ntfy is optional and only for development.

## Usage

```python
from servicios_common.mailer import build_message, send
msg = build_message("Weekly report", "me@example.com", "<h1>Hello</h1>", attachments=["report.xlsx"])
send(msg)                 # dry-run: writes outbox/<timestamp>-weekly-report.eml
send(msg, live=True)      # real send, only to MAIL_TO_DEMO

from servicios_common.alerts import send_push
send_push("Contract expiring", "Insurance ends in 7 days", priority=4, tags=["warning"])
```

## Sample data

```bash
~/.venvs/servicios/bin/python -m servicios_common.sample_data --out data/sample
~/.venvs/servicios/bin/python -m servicios_common.sample_data --out /tmp/x --end-date 2027-01-31 --excel /tmp/x/all.xlsx
```

Same `--seed` and `--end-date` always give the same data. The committed sample in `data/sample/`
uses the defaults (seed 42, ending 2026-11-15): 8,657 sales lines over 12 months, 4 branches,
60 products, 150 customers, 2,894 invoices and 26 contracts.

Built-in situations the demos rely on:

- Sales have weekly and yearly seasonality; Sundays are quiet; Stationery peaks in August.
- **Zamora (B03) dips** for 8 days ending 33 days before the end date (for anomaly detection).
- About 12% of inventory lines sit below their reorder point.
- Receivables include current, 1-30, 31-60, 61-90 and 90+ days overdue invoices.
- Contracts expire exactly 60/30/15/7/0 days out, plus some already expired and some far ahead.

## Tables

`branches`, `salespeople`, `products`, `customers`, `sales`, `targets`, `inventory`, `receivables`,
`contracts`, plus the extension tables `suppliers`, `product_suppliers`, `bank_movements`, `returns`. Column names are
English; demos translate labels to Spanish for customer-facing output.

### Extension tables

They use their own seeded streams (`random.Random(f"{seed}:<name>")`) and are built only from the original tables, so
the first nine CSV files are byte-identical to before (a test compares them with the committed files).

| Table | What it holds |
|---|---|
| `suppliers` | 8 invented suppliers: payment terms, a contact email on `example.com`, minimum order amount. |
| `product_suppliers` | Every product has one primary supplier (`is_primary = 1`, cost equals `products.unit_cost`); 24 products also have a slightly dearer alternate. `lead_days`, `pack_size`, `min_order_qty`. |
| `bank_movements` | One business account over the same 12 months: `date`, bank-style `description`, `deposit` or `withdrawal`, running `balance`. 3,031 lines. The opening balance (230,000.00) is `SampleData.bank_opening_balance`; the balance never drops below 50,000. |
| `returns` | 217 sales returns (about 3% of lines), each pointing at an `order_id` + `line_no`, 1 to 21 days after the sale, with the salesperson, branch and customer of the sale. |

What the bank lines are made of:

- A deposit for every receivable payment. 285 transfers settle several invoices of the same customer at once, and a
  deposit arrives 0 to 2 business days after the last payment. 65 invoices are paid in the books but their deposit would
  land after the end date, so they are "in transit" (`SampleData.in_transit_invoices`).
- A deposit of the cash sales (customers without credit) per branch and business day.
- A monthly payment to each supplier for what it supplied the previous month (primary supplier of each product), plus a
  6.96 transfer fee per payment, and a 406.00 account fee on the last business day of each month. Payment timing is
  simplified (7 to 14 days after month end); the suppliers' `payment_days` is informational.
- Deliberate oddities, so a reconciliation demo has something to find: 3 deposits nobody can explain, 1 supplier payment
  charged twice, 1 customer deposit that arrived 150.00 short, and 1 unknown charge.

The answer key is `data/sample/answers/bank_truth.csv` (also `SampleData.bank_truth`): for each bank line its `kind`
(`invoice_payment`, `cash_sales`, `supplier_payment`, `bank_fee`, `unmatched_deposit`, `duplicate_charge`,
`amount_mismatch`, `unmatched_withdrawal`), the invoices, customer, supplier or branch it belongs to, the period it
covers and the amount the books expect. **It is for tests, never shown in a demo.** It lives in its own folder so
`read_csv_tables` does not load it.

Returns are not netted from `receivables` or `sales`: changing those would move the original files. A demo that needs
net sales subtracts `returns.amount` itself.

### Excel files

```bash
~/.venvs/servicios/bin/python -m servicios_common.sample_data --out data/sample --excel-dir data/sample/excel \
    --excel-only suppliers product_suppliers bank_movements returns
```

writes one `.xlsx` per table (all tables if `--excel-only` is left out). The four committed files are in
`data/sample/excel/`. Excel files embed a creation time, so they are not byte-stable when regenerated; the CSV files are.
