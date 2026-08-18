"""Read-only data-quality inspection repositories."""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import datetime

from core.parsers import parse_month_header
from repositories.excel_repo import load_workbook_snapshot


def _missing_months(months: list[str]) -> list[str]:
    unique_months = sorted(set(months))
    if len(unique_months) < 2:
        return []
    current = datetime.strptime(unique_months[0], "%Y-%m")
    end = datetime.strptime(unique_months[-1], "%Y-%m")
    expected = []
    while current <= end:
        expected.append(current.strftime("%Y-%m"))
        if current.month == 12:
            current = current.replace(year=current.year + 1, month=1)
        else:
            current = current.replace(month=current.month + 1)
    return [month for month in expected if month not in unique_months]


def _text(value) -> str:
    return str(value or "").strip()


def _duplicate_summary(values: list[str]) -> dict:
    counts = Counter(value for value in values if value)
    duplicates = sorted(
        (
            {"value": value, "rows": count}
            for value, count in counts.items()
            if count > 1
        ),
        key=lambda item: (-item["rows"], item["value"]),
    )
    return {
        "duplicate_value_count": len(duplicates),
        "extra_duplicate_rows": sum(item["rows"] - 1 for item in duplicates),
        "samples": duplicates[:20],
    }


def inspect_excel_quality(
    file_path: str,
    sheet_name: str,
    required_headers: tuple[str, ...],
    critical_headers: tuple[str, ...],
    check_month_columns: bool = False,
) -> dict:
    """Return bounded structural and identity-field quality facts."""

    workbook = load_workbook_snapshot(file_path, sheet_name)
    if sheet_name not in workbook.sheetnames:
        return {
            "status": "error",
            "message": f"不存在工作表：{sheet_name}",
        }

    rows = list(workbook[sheet_name].iter_rows(values_only=True))
    header_values = rows[0] if rows else ()
    headers = tuple(_text(value) for value in header_values)
    nonblank_headers = [header for header in headers if header]
    duplicate_headers = _duplicate_summary(nonblank_headers)
    missing_headers = [header for header in required_headers if header not in headers]
    indexes = {
        header: index
        for index, header in enumerate(headers)
        if header and header not in headers[:index]
    }
    data_rows = [
        row
        for row in rows[1:]
        if any(value not in (None, "") for value in row)
    ]

    missing_value_rows = {}
    for header in critical_headers:
        if header not in indexes:
            missing_value_rows[header] = None
            continue
        index = indexes[header]
        missing_value_rows[header] = sum(
            1
            for row in data_rows
            if index >= len(row) or not _text(row[index])
        )

    parent_values = []
    child_values = []
    msku_values = []
    parent_child_pairs = []
    for row in data_rows:
        parent = (
            _text(row[indexes["父ASIN"]]).upper()
            if "父ASIN" in indexes and indexes["父ASIN"] < len(row)
            else ""
        )
        child = (
            _text(row[indexes["子ASIN"]]).upper()
            if "子ASIN" in indexes and indexes["子ASIN"] < len(row)
            else ""
        )
        msku = (
            _text(row[indexes["MSKU"]]).upper()
            if "MSKU" in indexes and indexes["MSKU"] < len(row)
            else ""
        )
        if parent:
            parent_values.append(parent)
        if child:
            child_values.append(child)
        if msku:
            msku_values.append(msku)
        if parent and child:
            parent_child_pairs.append(f"{parent}|{child}")

    result = {
        "status": "available" if not missing_headers else "error",
        "sheet": sheet_name,
        "row_count": len(data_rows),
        "column_count": len(headers),
        "missing_required_headers": missing_headers,
        "duplicate_headers": duplicate_headers,
        "missing_value_rows": missing_value_rows,
        "unique_parent_asins": len(set(parent_values)),
        "unique_child_asins": len(set(child_values)),
        "unique_mskus": len(set(msku_values)),
        "duplicate_child_asins": _duplicate_summary(child_values),
        "duplicate_mskus": _duplicate_summary(msku_values),
        "duplicate_parent_child_pairs": _duplicate_summary(parent_child_pairs),
    }
    if missing_headers:
        result["message"] = f"缺少字段：{missing_headers[0]}"

    if check_month_columns:
        recognized_months = [
            month
            for value in header_values
            if (month := parse_month_header(value))
        ]
        result["month_columns"] = {
            "count": len(recognized_months),
            "start_month": min(recognized_months) if recognized_months else None,
            "end_month": max(recognized_months) if recognized_months else None,
            "duplicate_months": _duplicate_summary(recognized_months),
            "missing_months": _missing_months(recognized_months),
        }

    return result


def inspect_finance_quality(file_path: str) -> dict:
    """Return bounded quality facts from the read-only finance database."""

    connection = sqlite3.connect(
        f"file:{file_path}?mode=ro",
        uri=True,
        timeout=10,
    )
    connection.row_factory = sqlite3.Row
    try:
        reports = connection.execute(
            """
            SELECT report_month, uploaded_at, source_filename
            FROM finance_reports
            ORDER BY report_month ASC
            """
        ).fetchall()
        row_summary = connection.execute(
            """
            SELECT
                COUNT(*) AS row_count,
                COUNT(DISTINCT CASE
                    WHEN parent_asin IS NOT NULL AND TRIM(parent_asin) <> ''
                    THEN UPPER(TRIM(parent_asin))
                END) AS unique_parent_asins,
                SUM(CASE
                    WHEN parent_asin IS NULL OR TRIM(parent_asin) = '' THEN 1
                    ELSE 0
                END) AS missing_parent_asin_rows,
                SUM(CASE
                    WHEN product_name IS NULL OR TRIM(product_name) = '' THEN 1
                    ELSE 0
                END) AS missing_product_name_rows
            FROM finance_report_rows
            """
        ).fetchone()
        duplicate_groups = connection.execute(
            """
            SELECT report_id, UPPER(TRIM(parent_asin)) AS parent_asin, COUNT(*) AS rows
            FROM finance_report_rows
            WHERE parent_asin IS NOT NULL AND TRIM(parent_asin) <> ''
            GROUP BY report_id, UPPER(TRIM(parent_asin))
            HAVING COUNT(*) > 1
            ORDER BY rows DESC, parent_asin ASC
            """
        ).fetchall()

        report_months = [row["report_month"] for row in reports if row["report_month"]]
        duplicate_report_months = _duplicate_summary(report_months)
        return {
            "status": "available",
            "report_count": len(reports),
            "distinct_report_months": len(set(report_months)),
            "start_month": min(report_months) if report_months else None,
            "end_month": max(report_months) if report_months else None,
            "missing_months": _missing_months(report_months),
            "duplicate_report_months": duplicate_report_months,
            "row_count": int(row_summary["row_count"] or 0),
            "unique_parent_asins": int(row_summary["unique_parent_asins"] or 0),
            "missing_parent_asin_rows": int(row_summary["missing_parent_asin_rows"] or 0),
            "missing_product_name_rows": int(row_summary["missing_product_name_rows"] or 0),
            "duplicate_report_parent_groups": len(duplicate_groups),
            "extra_duplicate_report_parent_rows": sum(
                int(row["rows"]) - 1 for row in duplicate_groups
            ),
            "duplicate_report_parent_samples": [
                {
                    "report_id": row["report_id"],
                    "parent_asin": row["parent_asin"],
                    "rows": row["rows"],
                }
                for row in duplicate_groups[:20]
            ],
            "latest_report_uploaded_at": reports[-1]["uploaded_at"] if reports else None,
            "latest_source_filename": reports[-1]["source_filename"] if reports else None,
        }
    finally:
        connection.close()
