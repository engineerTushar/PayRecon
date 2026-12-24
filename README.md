# PayRecon — Payment Reconciliation Prototype

PayRecon compares an e-commerce platform's internal payment records with a payment-gateway settlement export. It identifies missing records, amount/status mismatches, and repeated gateway transaction IDs.

## Stack
- MySQL 8+
- Python
- Pandas
- Streamlit

## Features
- CSV import for internal and gateway transactions
- Relational storage with primary/foreign keys and unique constraints
- SQL indexes for order and transaction lookups
- Discrepancy detection and downloadable report
- Transactional database writes with commit/rollback
- Basic query timing comparison and `EXPLAIN` output

## Setup (Windows PowerShell)

1. Install MySQL 8+ and make sure the MySQL service is running.
2. Open MySQL Workbench or phpMyAdmin and execute `schema.sql`.
3. In this project folder, create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

4. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

5. Copy `.env.example` to `.env` and enter your MySQL credentials.
6. Start the application:

   ```powershell
   streamlit run app.py
   ```

7. Upload the two CSV files from `sample_data/` and click **Run reconciliation**.

## CSV formats

Internal file must contain: `internal_txn_id, order_id, amount, status`

Gateway file must contain: `gateway_txn_id, order_id, amount, status`

Optional date columns (`created_at`, `settled_at`) are stored when supplied.

## Important scope and limitations
This is a portfolio prototype using synthetic data. It is not connected to a live payment provider and does not move or settle money. Matching is based on `order_id`, amount, and status; real systems need provider-specific reference mapping, fees, partial refunds, chargebacks, settlement windows, currency handling, audit controls, access control, and exception workflows.

Do not claim a performance percentage until you have run repeatable benchmarks on your own dataset and recorded the results. The included benchmark is illustrative and single-run timings are not statistically reliable.
