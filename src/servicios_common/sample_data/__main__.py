"""Command line: ``python -m servicios_common.sample_data --out data/sample``."""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from .generator import DEFAULT_END, DEFAULT_SEED, generate, write_csv, write_excel, write_excel_files


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the fictional business sample data.")
    parser.add_argument("--out", type=Path, default=Path("data/sample"), help="output folder for the CSV files")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--end-date", type=date.fromisoformat, default=DEFAULT_END,
                        help="last day of data, YYYY-MM-DD (default: fixed date used by the committed sample)")
    parser.add_argument("--excel", type=Path, help="also write one Excel workbook with every table")
    parser.add_argument("--excel-dir", type=Path, help="also write one Excel file per table into this folder")
    parser.add_argument("--excel-only", nargs="+", metavar="TABLE", help="with --excel-dir, only these tables")
    args = parser.parse_args()

    sample = generate(seed=args.seed, end_date=args.end_date)
    for path in write_csv(sample, args.out):
        print(path)
    if args.excel:
        print(write_excel(sample, args.excel))
    if args.excel_dir:
        for path in write_excel_files(sample, args.excel_dir, args.excel_only):
            print(path)
    print(f"{sample.business_name}: {len(sample.sales)} sales lines, {len(sample.receivables)} invoices, "
          f"{len(sample.contracts)} contracts, {len(sample.suppliers)} suppliers, {len(sample.bank_movements)} bank lines, "
          f"{len(sample.returns)} returns, ending {sample.end_date}")


if __name__ == "__main__":
    main()
