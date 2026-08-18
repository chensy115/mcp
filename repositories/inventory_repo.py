"""Read-only inventory workbook repository."""

from repositories.excel_repo import WorkbookSnapshot, load_workbook_snapshot


def load_inventory_workbook(
    file_path: str,
    sheet_name: str,
) -> WorkbookSnapshot:
    return load_workbook_snapshot(file_path, sheet_name)


def load_inventory_value_workbook(
    file_path: str,
    sheet_name: str,
) -> WorkbookSnapshot:
    return load_workbook_snapshot(file_path, sheet_name)
