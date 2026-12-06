"""Audit generated inputs, build clean tables, and run the Part A SQL queries."""

from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RAW = DATA / "raw"
CLEAN = DATA / "clean"
CITIES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "chennai": "Chennai", "madras": "Chennai",
    "kolkata": "Kolkata", "calcutta": "Kolkata",
    "delhi": "Delhi", "new delhi": "Delhi",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
    "pune": "Pune",
}
AUTO_RENEW = {"yes": "Yes", "y": "Yes", "no": "No", "n": "No"}


def markdown_table(columns, rows):
    print("| " + " | ".join(columns) + " |")
    print("| " + " | ".join("---" for _ in columns) + " |")
    for row in rows:
        print("| " + " | ".join(map(str, row)) + " |")
    print()


def audit_table(name, table, primary_key):
    missing = table.isna().sum()
    print(f"#### Raw {name}\n")
    print(f"Shape **{table.shape[0]:,} rows × {table.shape[1]} columns**. "
          f"Exact duplicate rows **{table.duplicated().sum():,}**. "
          f"Distinct `{primary_key}` values **{table[primary_key].nunique():,}**.\n")
    markdown_table(
        ["Column", "Inferred pandas dtype", "Missing", "Missing %"],
        ((column, str(table[column].dtype), missing[column],
          f"{100 * missing[column] / len(table):.2f}%") for column in table),
    )


def invalid_age(ages):
    return ages.notna() & ~ages.between(10, 100)


def spellings(values):
    return ", ".join(f"`{value!r}`" for value in sorted(values.dropna().unique()))


def audit_inputs(subscribers, recharges):
    audit_table("subscribers", subscribers, "subscriber_id")
    bad_ages = subscribers.loc[invalid_age(subscribers["age"]), "age"]
    print(f"- Ages outside 10–100 **{len(bad_ages)}**. "
          f"Values and frequencies are {bad_ages.value_counts().sort_index().to_dict()}.")
    for column in ("city", "auto_renew", "payment_mode"):
        values = subscribers[column]
        print(f"- `{column}` has **{values.nunique()}** distinct nonblank spellings. "
              f"{spellings(values)}.")
    print("\nMissing next-cycle amounts are retained. The generator leaves these "
          "blank for churned subscribers.\n")

    audit_table("recharges", recharges, "recharge_id")
    amounts = pd.to_numeric(recharges["amount_inr"], errors="coerce")
    bad_amounts = recharges["amount_inr"].notna() & amounts.isna()
    orphan_rows = ~recharges["subscriber_id"].isin(subscribers["subscriber_id"])
    dates = pd.to_datetime(recharges["recharge_date"], format="%Y-%m-%d", errors="coerce")
    print(f"- Nonblank amounts that are not plain numbers **{bad_amounts.sum()}**.")
    print(f"- Recharge rows with nonexistent subscribers **{orphan_rows.sum()}**.")
    print(f"- Distinct subscriber IDs in recharges **{recharges['subscriber_id'].nunique()}**, "
          f"including **{recharges.loc[orphan_rows, 'subscriber_id'].nunique()}** unknown IDs.")
    print(f"- Status has **{recharges['status'].nunique()}** distinct nonblank spellings. "
          f"{spellings(recharges['status'])}.")
    print(f"- Unparseable nonblank dates **{(recharges['recharge_date'].notna() & dates.isna()).sum()}**.\n")


def clean_subscribers(raw):
    subscribers = raw.drop_duplicates().copy()
    cities = subscribers["city"].str.strip().str.lower().map(CITIES)
    auto_renew = subscribers["auto_renew"].str.strip().str.lower().map(AUTO_RENEW)
    if (subscribers["city"].notna() & cities.isna()).any():
        raise ValueError("Unrecognized city spelling")
    if (subscribers["auto_renew"].notna() & auto_renew.isna()).any():
        raise ValueError("Unrecognized auto-renew spelling")
    ages = invalid_age(subscribers["age"])
    print("#### Subscriber cleaning\n")
    print(f"- Removed **{len(raw) - len(subscribers)}** exact duplicates.")
    print(f"- Trimmed and normalized city names, including aliases. "
          f"Changed **{(cities.notna() & cities.ne(subscribers['city'])).sum()}** values.")
    print(f"- Mapped auto-renew spellings to Yes or No. "
          f"Changed **{(auto_renew.notna() & auto_renew.ne(subscribers['auto_renew'])).sum()}** values.")
    print(f"- Set **{ages.sum()}** ages outside 10–100 to missing. "
          "Existing blanks were preserved.\n")
    subscribers = subscribers.assign(
        city=cities, auto_renew=auto_renew,
        age=subscribers["age"].mask(ages).astype("Int64"),
    )
    print(f"**{len(subscribers):,}** subscribers, **{subscribers['age'].isna().sum()}** missing "
          f"ages, **{subscribers['payment_mode'].isna().sum()}** missing payment modes, "
          f"and **{subscribers['next_cycle_recharge_inr'].isna().sum()}** blank next-cycle amounts. "
          f"**{subscribers['churned'].sum()}** churned (**{subscribers['churned'].mean():.2%}**).\n")
    markdown_table(["City", "Subscribers"], subscribers["city"].value_counts().items())
    markdown_table(["Auto-renew", "Subscribers"], subscribers["auto_renew"].value_counts().items())
    return subscribers


def clean_recharges(raw, subscribers):
    deduped = raw.drop_duplicates()
    known = deduped["subscriber_id"].isin(subscribers["subscriber_id"])
    recharges = deduped.loc[known].copy()
    statuses = recharges["status"].str.lower()
    amounts = pd.to_numeric(recharges["amount_inr"], errors="coerce")
    rebuild = recharges["amount_inr"].notna() & amounts.isna()
    monthly = subscribers.set_index("subscriber_id")["monthly_recharge_inr"]
    rebuilt = recharges.loc[rebuild, "subscriber_id"].map(monthly)
    if rebuilt.isna().any():
        raise ValueError("Cannot rebuild a recharge amount without a monthly recharge")
    amounts.loc[rebuild] = rebuilt
    dates = pd.to_datetime(recharges["recharge_date"], format="%Y-%m-%d", errors="raise")
    print("#### Recharge and plan cleaning\n")
    print(f"- Removed **{len(raw) - len(deduped)}** exact duplicates, "
          f"then removed **{(~known).sum()}** orphan recharge rows.")
    print(f"- Lowercased status, changing **{(statuses.notna() & statuses.ne(recharges['status'])).sum():,}** values.")
    print(f"- Converted **{recharges['amount_inr'].notna().sum() - rebuild.sum():,}** amounts directly "
          f"and rebuilt **{rebuild.sum()}** nonnumeric amounts from the subscriber's monthly recharge.")
    print(f"- Parsed **{dates.notna().sum():,}** recharge dates with the ISO date format.")
    print("- Copied the plans CSV byte for byte. Changed **0** plan rows.\n")
    recharges = recharges.assign(status=statuses, amount_inr=amounts, recharge_date=dates)
    revenue = recharges.loc[recharges["status"].eq("success"), "amount_inr"].sum()
    print(f"**{len(recharges):,}** clean recharge rows. "
          f"Total successful recharge amount **INR {revenue:,.0f}**.\n")
    markdown_table(["Status", "Recharges"], recharges["status"].value_counts().items())
    return recharges


def store_tables(subscribers, recharges, plans):
    CLEAN.mkdir(parents=True, exist_ok=True)
    subscribers.to_csv(CLEAN / "subscribers.csv", index=False)
    recharges.to_csv(CLEAN / "recharges.csv", index=False, date_format="%Y-%m-%d")
    shutil.copyfile(RAW / "plans.csv", CLEAN / "plans.csv")

    # Build a fresh database before publishing it so failed loads preserve the old one.
    with TemporaryDirectory(dir=DATA) as staging:
        database = Path(staging) / "tataplay.db"
        with closing(sqlite3.connect(database)) as connection:
            subscribers.to_sql("subscribers", connection, index=False)
            recharges.assign(
                recharge_date=recharges["recharge_date"].dt.strftime("%Y-%m-%d")
            ).to_sql("recharges", connection, index=False)
            plans.to_sql("plans", connection, index=False)
        database.replace(DATA / "tataplay.db")


def run_queries(subscribers, recharges, plans):
    query_file = ROOT / "sql" / "queries.sql"
    statements = []
    statement = ""
    for line in query_file.read_text(encoding="utf-8").splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            statements.append(statement)
            statement = ""
    if len(statements) != 4 or statement.strip():
        raise ValueError("Expected four complete SQL queries")

    with closing(sqlite3.connect(DATA / "tataplay.db")) as connection:
        revenue, no_success, ranks, running = [
            pd.read_sql_query(query, connection) for query in statements
        ]

    print("#### Q1 — Revenue by plan\n")
    markdown_table(
        ["Plan", "Total revenue (INR)", "Average amount (INR)", "Distinct subscribers"],
        ((row.plan_name, f"{row.total_revenue:.0f}", f"{row.average_amount:.2f}",
          row.distinct_subscribers) for row in revenue.itertuples()),
    )
    successful = recharges.loc[recharges["status"].eq("success")]
    joined = successful.merge(subscribers[["subscriber_id", "plan_id"]], on="subscriber_id")
    joined = joined.merge(plans[["plan_id", "plan_name"]], on="plan_id")
    pandas_revenue = joined.groupby("plan_name").agg(
        total_revenue=("amount_inr", "sum"),
        average_amount=("amount_inr", "mean"),
        distinct_subscribers=("subscriber_id", "nunique"),
    )
    pd.testing.assert_frame_equal(
        revenue.set_index("plan_name").sort_index(), pandas_revenue.sort_index(),
        check_dtype=False,
    )
    print("A pandas groupby independently matched all three SQL aggregates for every plan.\n")

    print("#### Q2 — Subscribers without a successful recharge\n")
    print(f"**{len(no_success)}** subscribers had no successful recharge. "
          f"**{no_success['tenure_months'].eq(0).sum()}** had zero months of tenure. "
          "The LEFT JOIN retains subscribers without a successful match so the NULL "
          "recharge key can identify them. An INNER JOIN would discard those subscribers.\n")

    print("#### Q3 — Ranking within each city\n")
    cities = subscribers["city"].dropna().unique()
    winners = ranks.loc[ranks["city_row"].eq(1)].groupby("city").size()
    if set(winners.index) != set(cities) or not winners.eq(1).all():
        raise ValueError("Expected one ROW_NUMBER winner for every city")
    top_ranks = ranks.loc[ranks["spend_rank"].eq(1)].groupby("city").size()
    markdown_table(["City", "RANK = 1", "ROW_NUMBER = 1"],
                   ((city, top_ranks[city], winners[city]) for city in winners.index))
    kolkata = ranks.loc[ranks["city"].eq("Kolkata")].head(4)
    markdown_table(["Subscriber", "Total (INR)", "RANK", "DENSE_RANK", "ROW_NUMBER"],
                   kolkata.drop(columns="city").itertuples(index=False, name=None))
    print("Use ROW_NUMBER with subscriber ID as the tie-breaker when exactly one "
          "winner per city is required. RANK and DENSE_RANK both assign 1 to "
          "all joint leaders. RANK skips positions after ties, while DENSE_RANK "
          "keeps positions consecutive. The ranking population is subscribers "
          "with at least one successful recharge.\n")

    print("#### Q4 — Running total for TP00010\n")
    markdown_table(["Recharge date", "Recharge ID", "Amount (INR)", "Running total (INR)"],
                   running.itertuples(index=False, name=None))
    print(f"**{len(running)}** successful recharges, ending at "
          f"**INR {running['running_total'].iloc[-1]:,.0f}**.\n")


def main():
    subscribers = pd.read_csv(RAW / "subscribers.csv")
    recharges = pd.read_csv(RAW / "recharges.csv")
    plans = pd.read_csv(RAW / "plans.csv")
    audit_inputs(subscribers, recharges)
    subscribers = clean_subscribers(subscribers)
    recharges = clean_recharges(recharges, subscribers)
    store_tables(subscribers, recharges, plans)
    run_queries(subscribers, recharges, plans)


if __name__ == "__main__":
    main()
