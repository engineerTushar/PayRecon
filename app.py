
import os
import time
from decimal import Decimal
from pathlib import Path

import mysql.connector
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

# Load database credentials from .env
load_dotenv(Path(__file__).with_name(".env"))

st.set_page_config(
    page_title="PayRecon",
    page_icon="💳",
    layout="wide"
)

st.title("PayRecon")
st.caption("Payment reconciliation and discrepancy detection system")

REQUIRED_INTERNAL = {
    "internal_txn_id", "order_id", "amount", "status"
}

REQUIRED_GATEWAY = {
    "gateway_txn_id", "order_id", "amount", "status"
}


# DATABASE CONNECTION
def get_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "payrecon")
    )


# CSV VALIDATION
def clean_frame(df, required, label):

    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"{label} CSV missing columns: {', '.join(sorted(missing))}"
        )

    for col in [
        "internal_txn_id",
        "gateway_txn_id",
        "order_id",
        "status"
    ]:
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str).str.strip()

    if (df["order_id"] == "").any():
        raise ValueError("Empty order_id found.")

    if "internal_txn_id" in df.columns:
        if (df["internal_txn_id"] == "").any():
            raise ValueError("Empty internal transaction ID found.")

    if "gateway_txn_id" in df.columns:
        if (df["gateway_txn_id"] == "").any():
            raise ValueError("Empty gateway transaction ID found.")

    df["amount"] = pd.to_numeric(
        df["amount"], errors="coerce"
    )

    if df["amount"].isna().any() or (df["amount"] < 0).any():
        raise ValueError("Invalid or negative transaction amount.")

    df["status"] = df["status"].str.upper()

    # Normalize optional date columns
    for col in ["created_at", "settled_at"]:
        if col in df.columns:
            parsed = pd.to_datetime(df[col], errors="coerce")
            df[col] = [
                None if pd.isna(v) else v.to_pydatetime()
                for v in parsed
            ]

    return df


# RECONCILIATION ENGINE
def reconcile(internal, gateway):

    issues = []

    internal_orders = set(internal["order_id"])

    # Detect duplicate gateway transaction IDs
    duplicates = gateway[
        gateway.duplicated("gateway_txn_id", keep=False)
    ]

    for txn_id, group in duplicates.groupby("gateway_txn_id"):

        row = group.iloc[0]

        issues.append({
            "order_id": str(row["order_id"]),
            "internal_txn_id": None,
            "gateway_txn_id": str(txn_id),
            "issue_type": "DUPLICATE_GATEWAY_TXN",
            "internal_amount": None,
            "gateway_amount": float(row["amount"])
        })

    gateway_by_order = {
        order_id: group
        for order_id, group in gateway.groupby("order_id")
    }

    # Compare internal transactions against gateway records
    for _, internal_row in internal.iterrows():

        matches = gateway_by_order.get(internal_row["order_id"])

        if matches is None:

            issues.append({
                "order_id": internal_row["order_id"],
                "internal_txn_id": internal_row["internal_txn_id"],
                "gateway_txn_id": None,
                "issue_type": "MISSING_GATEWAY_RECORD",
                "internal_amount": float(internal_row["amount"]),
                "gateway_amount": None
            })

            continue

        gateway_row = matches.iloc[0]

        # Amount mismatch
        if abs(
            float(internal_row["amount"])
            - float(gateway_row["amount"])
        ) >= 0.005:

            issues.append({
                "order_id": internal_row["order_id"],
                "internal_txn_id": internal_row["internal_txn_id"],
                "gateway_txn_id": gateway_row["gateway_txn_id"],
                "issue_type": "AMOUNT_MISMATCH",
                "internal_amount": float(internal_row["amount"]),
                "gateway_amount": float(gateway_row["amount"])
            })

        # Payment status mismatch
        if internal_row["status"] != gateway_row["status"]:

            issues.append({
                "order_id": internal_row["order_id"],
                "internal_txn_id": internal_row["internal_txn_id"],
                "gateway_txn_id": gateway_row["gateway_txn_id"],
                "issue_type": "STATUS_MISMATCH",
                "internal_amount": float(internal_row["amount"]),
                "gateway_amount": float(gateway_row["amount"])
            })

    # Gateway records missing from internal system
    gateway_only = gateway[
        ~gateway["order_id"].isin(internal_orders)
    ]

    for _, row in gateway_only.iterrows():

        issues.append({
            "order_id": row["order_id"],
            "internal_txn_id": None,
            "gateway_txn_id": row["gateway_txn_id"],
            "issue_type": "MISSING_INTERNAL_RECORD",
            "internal_amount": None,
            "gateway_amount": float(row["amount"])
        })

    return pd.DataFrame(
        issues,
        columns=[
            "order_id",
            "internal_txn_id",
            "gateway_txn_id",
            "issue_type",
            "internal_amount",
            "gateway_amount"
        ]
    )


# CONVERT PANDAS MISSING VALUES TO MYSQL NULL
def nullable_text(value):

    return None if pd.isna(value) else str(value)


def nullable_amount(value):

    if pd.isna(value):
        return None

    return Decimal(str(value)).quantize(
        Decimal("0.01")
    )


# SAVE RESULTS USING MYSQL TRANSACTION
def save_run(internal, gateway, issues):

    connection = get_connection()
    cursor = connection.cursor()

    try:

        connection.start_transaction()

        cursor.execute(
            """
            INSERT INTO reconciliation_runs
            (internal_count, gateway_count)
            VALUES (%s, %s)
            """,
            (len(internal), len(gateway))
        )

        run_id = cursor.lastrowid

        # Save internal transactions
        internal_rows = []

        for row in internal.itertuples(index=False):

            internal_rows.append((
                run_id,
                str(row.internal_txn_id),
                str(row.order_id),
                Decimal(str(row.amount)).quantize(
                    Decimal("0.01")
                ),
                str(row.status),
                getattr(row, "created_at", None)
            ))

        cursor.executemany(
            """
            INSERT INTO internal_transactions
            (run_id, internal_txn_id, order_id,
             amount, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            internal_rows
        )

        # Save gateway transactions
        gateway_rows = []

        for row in gateway.itertuples(index=False):

            gateway_rows.append((
                run_id,
                str(row.gateway_txn_id),
                str(row.order_id),
                Decimal(str(row.amount)).quantize(
                    Decimal("0.01")
                ),
                str(row.status),
                getattr(row, "settled_at", None)
            ))

        cursor.executemany(
            """
            INSERT INTO gateway_transactions
            (run_id, gateway_txn_id, order_id,
             amount, status, settled_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            gateway_rows
        )

        # Save discrepancies
        # IMPORTANT: Convert NaN into Python None before SQL insertion.
        issue_rows = []

        for row in issues.itertuples(index=False):

            issue_rows.append((
                run_id,
                str(row.order_id),
                nullable_text(row.internal_txn_id),
                nullable_text(row.gateway_txn_id),
                str(row.issue_type),
                nullable_amount(row.internal_amount),
                nullable_amount(row.gateway_amount)
            ))

        if issue_rows:

            cursor.executemany(
                """
                INSERT INTO reconciliation_results
                (run_id, order_id, internal_txn_id,
                 gateway_txn_id, issue_type,
                 internal_amount, gateway_amount)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                issue_rows
            )

        connection.commit()

        return run_id

    except Exception:

        connection.rollback()
        raise

    finally:

        cursor.close()
        connection.close()


# DATABASE PERFORMANCE BENCHMARK
def benchmark_gateway_lookup(run_id, order_id):

    connection = get_connection()
    cursor = connection.cursor()

    try:

        queries = {
            "Index ignored": """
                SELECT gateway_txn_id, amount, status
                FROM gateway_transactions
                IGNORE INDEX (idx_gateway_order)
                WHERE run_id = %s AND order_id = %s
            """,

            "Index available": """
                SELECT gateway_txn_id, amount, status
                FROM gateway_transactions
                WHERE run_id = %s AND order_id = %s
            """
        }

        timings = {}

        for label, query in queries.items():

            start = time.perf_counter()

            cursor.execute(query, (run_id, order_id))
            cursor.fetchall()

            timings[label] = (
                time.perf_counter() - start
            ) * 1000

        cursor.execute(
            """
            EXPLAIN
            SELECT gateway_txn_id, amount, status
            FROM gateway_transactions
            WHERE run_id = %s AND order_id = %s
            """,
            (run_id, order_id)
        )

        explain_result = cursor.fetchall()

        return timings, explain_result

    finally:

        cursor.close()
        connection.close()


# MAIN DASHBOARD
# Database credentials are intentionally not displayed.

internal_file = st.file_uploader(
    "Upload internal transactions CSV",
    type=["csv"]
)

gateway_file = st.file_uploader(
    "Upload gateway settlement CSV",
    type=["csv"]
)


if st.button(
    "Run reconciliation",
    type="primary",
    disabled=not (internal_file and gateway_file)
):

    try:

        internal_df = clean_frame(
            pd.read_csv(internal_file),
            REQUIRED_INTERNAL,
            "Internal"
        )

        gateway_df = clean_frame(
            pd.read_csv(gateway_file),
            REQUIRED_GATEWAY,
            "Gateway"
        )

        issues_df = reconcile(
            internal_df,
            gateway_df
        )

        run_id = save_run(
            internal_df,
            gateway_df,
            issues_df
        )

        st.session_state["last_run_id"] = run_id
        st.session_state["last_internal"] = internal_df
        st.session_state["last_gateway"] = gateway_df
        st.session_state["last_issues"] = issues_df

        st.success(
            f"Reconciliation completed successfully. Run ID: {run_id}"
        )

    except mysql.connector.Error as error:

        st.error(f"MySQL database error: {error}")

    except Exception as error:

        st.error(f"Could not complete reconciliation: {error}")


# DISPLAY RESULTS
if "last_run_id" in st.session_state:

    run_id = st.session_state["last_run_id"]

    internal_df = st.session_state["last_internal"]
    gateway_df = st.session_state["last_gateway"]
    issues_df = st.session_state["last_issues"]

    internal_orders = set(internal_df["order_id"])

    flagged_orders = (
        set(issues_df["order_id"]) & internal_orders
    )

    matched_orders = len(
        internal_orders - flagged_orders
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Internal transactions",
        f"{len(internal_df):,}"
    )

    col2.metric(
        "Gateway transactions",
        f"{len(gateway_df):,}"
    )

    col3.metric(
        "Discrepancy records",
        f"{len(issues_df):,}"
    )

    col4.metric(
        "Internal orders without flagged issues",
        f"{matched_orders:,}"
    )

    st.subheader("Discrepancy breakdown")

    if issues_df.empty:

        st.success("No discrepancies detected.")

    else:

        counts = (
            issues_df["issue_type"]
            .value_counts()
            .rename_axis("Issue type")
            .reset_index(name="Count")
        )

        st.bar_chart(
            counts.set_index("Issue type")
        )

        st.dataframe(
            issues_df,
            use_container_width=True
        )

        st.download_button(
            "Download discrepancy report",
            data=issues_df.to_csv(index=False).encode("utf-8"),
            file_name=f"payrecon_run_{run_id}_discrepancies.csv",
            mime="text/csv"
        )

    # PERFORMANCE SECTION
    st.subheader("Database query performance")

    st.caption(
        "Single-run timings are noisy. Repeat tests on larger datasets "
        "and compare medians before reporting improvements."
    )

    if st.button("Benchmark gateway lookup"):

        try:

            sample_order = str(
                gateway_df.iloc[0]["order_id"]
            )

            timings, explain_result = benchmark_gateway_lookup(
                run_id,
                sample_order
            )

            bench1, bench2 = st.columns(2)

            bench1.metric(
                "Index ignored",
                f"{timings['Index ignored']:.3f} ms"
            )

            bench2.metric(
                "Index available",
                f"{timings['Index available']:.3f} ms"
            )

            st.write("MySQL EXPLAIN output")
            st.write(explain_result)

        except Exception as error:

            st.error(f"Benchmark failed: {error}")


st.divider()

st.caption(
    "Prototype only. Uses uploaded test data. "
    "Not connected to a live payment gateway."
)
