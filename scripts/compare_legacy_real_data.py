"""Compare every refactored tool with the verified legacy source on real data.

The script redirects both implementations to explicitly supplied read-only NAS
files, selects representative identifiers without printing business values,
and compares complete return dictionaries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook

import core.metadata
import tools.batch
import tools.finance
import tools.forecast
import tools.inventory
import tools.products
import tools.sales
import tools.system


ROOT = Path(__file__).resolve().parents[1]
LEGACY_SOURCE = ROOT / "backups" / "mcp_server_pre_refactor_20260817.py.bak"

CURRENT_FUNCTIONS = {
    name: getattr(module, name)
    for module in [
        tools.batch,
        tools.finance,
        tools.forecast,
        tools.inventory,
        tools.products,
        tools.sales,
        tools.system,
    ]
    for name in dir(module)
    if name.startswith("get_") or name in {"search_product", "filter_products"}
}


def first_asins(path: Path, sheet_name: str) -> tuple[str, str]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        worksheet = workbook[sheet_name]
        rows = worksheet.iter_rows(values_only=True)
        headers = [str(value).strip() if value is not None else "" for value in next(rows)]
        parent_index = headers.index("父ASIN")
        child_index = headers.index("子ASIN")

        first_parent = ""
        first_child = ""
        for row in rows:
            parent = str(row[parent_index] or "").strip().upper()
            child = str(row[child_index] or "").strip().upper()
            first_parent = first_parent or parent
            first_child = first_child or child
            if first_parent and first_child:
                return first_parent, first_child
    finally:
        workbook.close()

    raise RuntimeError(f"No usable ASIN found in {path.name}/{sheet_name}")


def finance_parent(path: Path) -> str:
    uri = f"file:{path}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        row = connection.execute(
            """
            SELECT parent_asin
            FROM finance_report_rows
            WHERE parent_asin IS NOT NULL AND TRIM(parent_asin) <> ''
            LIMIT 1
            """
        ).fetchone()
    finally:
        connection.close()

    if not row:
        raise RuntimeError("No parent ASIN found in finance database")
    return str(row[0]).strip().upper()


def load_legacy(paths: dict[str, str]) -> dict[str, object]:
    source = LEGACY_SOURCE.read_text(encoding="utf-8")
    replacements = {
        '"/storage/sales_data.xlsx"': repr(paths["SALES_FILE"]),
        '"/storage/sales.xlsx"': repr(paths["CURRENT_SALES_FILE"]),
        '"/storage/inventory.xlsx"': repr(paths["INVENTORY_FILE"]),
        '"/storage/inventory_value.xlsx"': repr(paths["INVENTORY_VALUE_FILE"]),
        '"/finance/finance_profit.db"': repr(paths["FINANCE_DB_FILE"]),
    }
    for old, new in replacements.items():
        source = source.replace(old, new)

    namespace: dict[str, object] = {
        "__name__": "legacy_mcp_server_for_comparison",
        "__file__": str(LEGACY_SOURCE),
    }
    exec(compile(source, str(LEGACY_SOURCE), "exec"), namespace)
    return namespace


def patch_current_paths(paths: dict[str, str]) -> None:
    modules = [
        tools.batch,
        tools.finance,
        tools.forecast,
        tools.inventory,
        tools.products,
        tools.sales,
        tools.system,
    ]
    for module in modules:
        for name, value in paths.items():
            if hasattr(module, name):
                setattr(module, name, value)


def fixed_zoneinfo(key: str):
    """Portable test-only replacement when Windows has no tzdata package."""
    if key == "UTC":
        return timezone.utc
    if key == "Asia/Shanghai":
        return timezone(timedelta(hours=8), name="Asia/Shanghai")
    raise ValueError(f"Unsupported test timezone: {key}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--finance-file", required=True, type=Path)
    args = parser.parse_args()

    paths = {
        "SALES_FILE": str(args.data_root / "sales_data.xlsx"),
        "CURRENT_SALES_FILE": str(args.data_root / "sales.xlsx"),
        "INVENTORY_FILE": str(args.data_root / "inventory.xlsx"),
        "INVENTORY_VALUE_FILE": str(args.data_root / "inventory_value.xlsx"),
        "FINANCE_DB_FILE": str(args.finance_file),
    }
    for path in paths.values():
        if not Path(path).is_file():
            raise SystemExit(f"Missing data source: {path}")

    current_parent, current_child = first_asins(
        Path(paths["CURRENT_SALES_FILE"]), "Sheet1"
    )
    _, history_child = first_asins(Path(paths["SALES_FILE"]), "data")
    _, inventory_child = first_asins(Path(paths["INVENTORY_FILE"]), "Sheet1")
    _, inventory_value_child = first_asins(
        Path(paths["INVENTORY_VALUE_FILE"]), "库存情况"
    )
    finance_parent_asin = finance_parent(Path(paths["FINANCE_DB_FILE"]))

    legacy = load_legacy(paths)
    patch_current_paths(paths)
    legacy["ZoneInfo"] = fixed_zoneinfo
    core.metadata.ZoneInfo = fixed_zoneinfo

    cases = [
        ("get_sales_history", (history_child,), {}),
        ("get_current_sales", (current_child,), {}),
        ("get_inventory", (inventory_child,), {}),
        ("search_product", (current_child,), {"limit": 5}),
        ("get_inventory_value", (inventory_value_child,), {}),
        ("get_finance_history", (finance_parent_asin,), {}),
        ("get_product_catalog_summary", (), {"top_n": 5}),
        ("get_data_source_status", (), {}),
        ("get_sales_ranking", (), {"limit": 5}),
        ("get_inventory_ranking", (), {"limit": 5}),
        ("get_replenishment_forecast", (history_child,), {}),
        ("get_parent_children", (current_parent,), {}),
        (
            "get_product_batch",
            ([current_child],),
            {"datasets": ["current_sales", "inventory", "inventory_value"]},
        ),
        (
            "filter_products",
            ("今日销量", "gte", 0),
            {"order_by": "今日销量", "limit": 5},
        ),
    ]

    mismatches: list[str] = []
    for name, positional, keywords in cases:
        legacy_result = legacy[name](*positional, **keywords)
        current_result = CURRENT_FUNCTIONS[name](*positional, **keywords)
        if legacy_result != current_result:
            mismatches.append(name)
            print(f"MISMATCH {name}")
            keys = sorted(set(legacy_result) | set(current_result))
            for key in keys:
                legacy_value = legacy_result.get(key, "<missing>")
                current_value = current_result.get(key, "<missing>")
                if legacy_value == current_value:
                    continue
                legacy_hash = hashlib.sha256(
                    json.dumps(legacy_value, ensure_ascii=True, sort_keys=True, default=str).encode()
                ).hexdigest()[:12]
                current_hash = hashlib.sha256(
                    json.dumps(current_value, ensure_ascii=True, sort_keys=True, default=str).encode()
                ).hexdigest()[:12]
                print(
                    f"  DIFF key={key} legacy_type={type(legacy_value).__name__} "
                    f"current_type={type(current_value).__name__} "
                    f"legacy_hash={legacy_hash} current_hash={current_hash}"
                )
        else:
            print(f"MATCH    {name}")

    if mismatches:
        raise SystemExit(f"Real-data comparison failed: {', '.join(mismatches)}")

    print(f"All {len(cases)} real-data comparisons matched")


if __name__ == "__main__":
    main()
