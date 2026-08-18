"""Read-only finance database repository."""

from __future__ import annotations

import sqlite3

from core.schemas import FINANCE_FIELDS, FINANCE_RANKING_FIELDS


def _connect_readonly(file_path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(
        f"file:{file_path}?mode=ro",
        uri=True,
        timeout=10,
    )
    connection.row_factory = sqlite3.Row
    return connection


def fetch_finance_history_rows(
    file_path: str,
    parent_asin: str,
    start_month: str = "",
    end_month: str = "",
) -> list[sqlite3.Row]:
    connection = None
    try:
        connection = _connect_readonly(file_path)
        detail_columns = ", ".join(
            f"rows.{column_name} AS {column_name}"
            for _, column_name in FINANCE_FIELDS
        )
        conditions = []
        params = [parent_asin]
        if start_month:
            conditions.append("reports.report_month >= ?")
            params.append(start_month)
        if end_month:
            conditions.append("reports.report_month <= ?")
            params.append(end_month)
        where_sql = ""
        if conditions:
            where_sql = "WHERE " + " AND ".join(conditions)
        sql = f"""
            SELECT
                reports.report_month,
                reports.source_filename,
                reports.uploaded_at,
                reports.uploaded_by,
                reports.has_overseas_storage_rent,
                rows.row_no,
                {detail_columns}
            FROM finance_reports AS reports
            LEFT JOIN finance_report_rows AS rows
                ON rows.report_id = reports.id
                AND rows.parent_asin = ?
            {where_sql}
            ORDER BY reports.report_month ASC
        """
        return connection.execute(sql, tuple(params)).fetchall()
    finally:
        if connection is not None:
            connection.close()


def fetch_finance_ranking_rows(
    file_path: str,
    metric_column: str,
    start_month: str = "",
    end_month: str = "",
    aggregation: str = "sum",
    order: str = "desc",
    limit: int = 20,
    category: str = "",
) -> list[sqlite3.Row]:
    """Rank all parent ASINs with one bounded SQL query."""

    if metric_column not in FINANCE_RANKING_FIELDS.values():
        raise ValueError(f"不支持的财务字段：{metric_column}")
    if aggregation not in {"sum", "single_month"}:
        raise ValueError(f"不支持的聚合方式：{aggregation}")
    if order not in {"asc", "desc"}:
        raise ValueError(f"不支持的排序方式：{order}")

    conditions = [
        "rows.parent_asin IS NOT NULL",
        "TRIM(rows.parent_asin) <> ''",
        f"rows.{metric_column} IS NOT NULL",
    ]
    params: list[object] = []
    if start_month:
        conditions.append("reports.report_month >= ?")
        params.append(start_month)
    if end_month:
        conditions.append("reports.report_month <= ?")
        params.append(end_month)
    if category:
        conditions.append("rows.category = ?")
        params.append(category)

    where_sql = " AND ".join(conditions)
    order_sql = "ASC" if order == "asc" else "DESC"

    if aggregation == "sum":
        sql = f"""
            WITH filtered AS (
                SELECT
                    reports.report_month,
                    rows.row_no,
                    rows.parent_asin,
                    rows.product_name,
                    rows.category,
                    rows.{metric_column} AS metric_value
                FROM finance_report_rows AS rows
                JOIN finance_reports AS reports
                    ON reports.id = rows.report_id
                WHERE {where_sql}
            ),
            aggregated AS (
                SELECT
                    parent_asin,
                    SUM(metric_value) AS metric_value,
                    COUNT(DISTINCT report_month) AS months_count,
                    MIN(report_month) AS start_month,
                    MAX(report_month) AS end_month
                FROM filtered
                GROUP BY parent_asin
            ),
            latest_identity AS (
                SELECT
                    parent_asin,
                    product_name,
                    category,
                    ROW_NUMBER() OVER (
                        PARTITION BY parent_asin
                        ORDER BY report_month DESC, row_no DESC
                    ) AS identity_rank
                FROM filtered
            )
            SELECT
                aggregated.parent_asin,
                latest_identity.product_name,
                latest_identity.category,
                aggregated.metric_value,
                aggregated.months_count,
                aggregated.start_month,
                aggregated.end_month,
                COUNT(*) OVER () AS total_eligible_products
            FROM aggregated
            JOIN latest_identity
                ON latest_identity.parent_asin = aggregated.parent_asin
                AND latest_identity.identity_rank = 1
            ORDER BY
                aggregated.metric_value {order_sql},
                aggregated.parent_asin ASC
            LIMIT ?
        """
    else:
        sql = f"""
            WITH ranked_rows AS (
                SELECT
                    reports.report_month,
                    rows.row_no,
                    rows.parent_asin,
                    rows.product_name,
                    rows.category,
                    rows.{metric_column} AS metric_value,
                    ROW_NUMBER() OVER (
                        PARTITION BY rows.parent_asin
                        ORDER BY rows.row_no DESC
                    ) AS row_rank
                FROM finance_report_rows AS rows
                JOIN finance_reports AS reports
                    ON reports.id = rows.report_id
                WHERE {where_sql}
            )
            SELECT
                parent_asin,
                product_name,
                category,
                metric_value,
                1 AS months_count,
                report_month AS start_month,
                report_month AS end_month,
                COUNT(*) OVER () AS total_eligible_products
            FROM ranked_rows
            WHERE row_rank = 1
            ORDER BY metric_value {order_sql}, parent_asin ASC
            LIMIT ?
        """

    params.append(limit)
    connection = None
    try:
        connection = _connect_readonly(file_path)
        return connection.execute(sql, tuple(params)).fetchall()
    finally:
        if connection is not None:
            connection.close()


def fetch_latest_finance_report(file_path: str) -> sqlite3.Row | None:
    connection = None
    try:
        connection = _connect_readonly(file_path)
        return connection.execute(
            """
            SELECT
                report_month,
                uploaded_at,
                source_filename
            FROM finance_reports
            ORDER BY report_month DESC
            LIMIT 1
            """
        ).fetchone()
    finally:
        if connection is not None:
            connection.close()
