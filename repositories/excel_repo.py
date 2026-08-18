"""Read-only Excel repository primitives.

Repositories materialize worksheet rows before closing the openpyxl workbook.
Tool code receives a small workbook-compatible snapshot, so its validated
header, filtering, sorting, and response-building behavior remains unchanged.
"""

from __future__ import annotations

import os
from collections import OrderedDict
from dataclasses import dataclass
from threading import RLock
from typing import Iterator

from openpyxl import load_workbook

from core.metadata import get_source_metadata
from core.parsers import serialize_excel_value


@dataclass(frozen=True)
class WorksheetSnapshot:
    rows: tuple[tuple[object, ...], ...]

    def iter_rows(
        self,
        min_row: int | None = None,
        max_row: int | None = None,
        values_only: bool = False,
    ) -> Iterator[tuple[object, ...]]:
        if not values_only:
            raise ValueError("WorksheetSnapshot only supports values_only=True")
        start = max((min_row or 1) - 1, 0)
        stop = max_row if max_row is not None else len(self.rows)
        return iter(self.rows[start:stop])


@dataclass(frozen=True)
class WorkbookSnapshot:
    sheetnames: tuple[str, ...]
    sheets: dict[str, WorksheetSnapshot]

    def __getitem__(self, sheet_name: str) -> WorksheetSnapshot:
        return self.sheets[sheet_name]

    def close(self) -> None:
        """Compatibility no-op; the source workbook is already closed."""


@dataclass(frozen=True)
class _WorkbookCacheEntry:
    signature: tuple[int, int]
    snapshot: WorkbookSnapshot


_CACHE_MAX_ENTRIES = 8
_cache_lock = RLock()
_workbook_cache: OrderedDict[tuple[str, str], _WorkbookCacheEntry] = OrderedDict()
_cache_hits = 0
_cache_misses = 0


def _file_signature(file_path: str) -> tuple[int, int]:
    stat_result = os.stat(file_path)
    return stat_result.st_mtime_ns, stat_result.st_size


def _read_workbook_snapshot(file_path: str, sheet_name: str) -> WorkbookSnapshot:
    workbook = None
    try:
        workbook = load_workbook(
            file_path,
            read_only=True,
            data_only=True,
        )
        sheetnames = tuple(workbook.sheetnames)
        sheets: dict[str, WorksheetSnapshot] = {}
        if sheet_name in sheetnames:
            worksheet = workbook[sheet_name]
            sheets[sheet_name] = WorksheetSnapshot(
                rows=tuple(worksheet.iter_rows(values_only=True))
            )
        return WorkbookSnapshot(sheetnames=sheetnames, sheets=sheets)
    finally:
        if workbook is not None:
            workbook.close()


def load_workbook_snapshot(
    file_path: str,
    sheet_name: str,
) -> WorkbookSnapshot:
    """Load an immutable worksheet snapshot and reuse it until the file changes."""

    global _cache_hits, _cache_misses

    cache_key = (os.path.abspath(file_path), sheet_name)
    with _cache_lock:
        signature = _file_signature(file_path)
        cached = _workbook_cache.get(cache_key)
        if cached is not None and cached.signature == signature:
            _cache_hits += 1
            _workbook_cache.move_to_end(cache_key)
            return cached.snapshot

        _cache_misses += 1
        snapshot = _read_workbook_snapshot(file_path, sheet_name)
        final_signature = _file_signature(file_path)
        if final_signature != signature:
            # The source changed during the read; take one fresh, consistent snapshot.
            snapshot = _read_workbook_snapshot(file_path, sheet_name)
            final_signature = _file_signature(file_path)

        _workbook_cache[cache_key] = _WorkbookCacheEntry(
            signature=final_signature,
            snapshot=snapshot,
        )
        _workbook_cache.move_to_end(cache_key)
        while len(_workbook_cache) > _CACHE_MAX_ENTRIES:
            _workbook_cache.popitem(last=False)
        return snapshot


def clear_workbook_cache() -> None:
    """Clear cached snapshots; primarily useful for tests and maintenance."""

    global _cache_hits, _cache_misses
    with _cache_lock:
        _workbook_cache.clear()
        _cache_hits = 0
        _cache_misses = 0


def get_workbook_cache_stats() -> dict[str, int]:
    """Return non-sensitive cache counters for diagnostics."""

    with _cache_lock:
        return {
            "entries": len(_workbook_cache),
            "hits": _cache_hits,
            "misses": _cache_misses,
        }


def inspect_workbook_headers(file_path: str, sheet_name: str) -> tuple[str, ...]:
    """Open a workbook and return one validated header row without loading all data."""

    workbook = None
    try:
        workbook = load_workbook(
            file_path,
            read_only=True,
            data_only=True,
        )
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"不存在工作表：{sheet_name}")
        values = next(
            workbook[sheet_name].iter_rows(
                min_row=1,
                max_row=1,
                values_only=True,
            ),
            (),
        )
        return tuple(
            str(value).strip() if value is not None else ""
            for value in values
        )
    finally:
        if workbook is not None:
            workbook.close()


def read_batch_asin_rows(
    file_path: str,
    sheet_name: str,
    asins: list[str]
) -> tuple[dict, dict]:
    """
    从 Excel 中一次性查询多个父ASIN或子ASIN。

    返回：
    1. 每个查询ASIN对应的匹配记录
    2. 数据源 metadata
    """

    workbook = None

    try:
        workbook = load_workbook_snapshot(file_path, sheet_name)

        if sheet_name not in workbook.sheetnames:
            raise ValueError(
                f"不存在工作表：{sheet_name}"
            )

        worksheet = workbook[sheet_name]

        header_values = next(
            worksheet.iter_rows(
                min_row=1,
                max_row=1,
                values_only=True
            ),
            ()
        )

        headers = [
            str(value).strip()
            if value is not None
            else ""
            for value in header_values
        ]

        if "父ASIN" not in headers:
            raise ValueError(
                "缺少字段：父ASIN"
            )

        if "子ASIN" not in headers:
            raise ValueError(
                "缺少字段：子ASIN"
            )

        parent_index = headers.index(
            "父ASIN"
        )

        child_index = headers.index(
            "子ASIN"
        )

        target_asins = set(asins)

        result = {
            asin: []
            for asin in asins
        }

        for row in worksheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            def get_text(index):
                if (
                    index >= len(row)
                    or row[index] is None
                ):
                    return ""

                return str(
                    row[index]
                ).strip().upper()

            parent_asin = get_text(
                parent_index
            )

            child_asin = get_text(
                child_index
            )

            matched_queries = set()

            if parent_asin in target_asins:
                matched_queries.add(
                    parent_asin
                )

            if child_asin in target_asins:
                matched_queries.add(
                    child_asin
                )

            if not matched_queries:
                continue

            record = {}

            for index, header in enumerate(
                headers
            ):
                if not header:
                    continue

                value = (
                    row[index]
                    if index < len(row)
                    else None
                )

                record[header] = (
                    serialize_excel_value(
                        value
                    )
                )

            for query_asin in matched_queries:
                result[query_asin].append(
                    record
                )

        metadata = get_source_metadata(
            file_path
        )

        return result, metadata

    finally:
        if workbook is not None:
            workbook.close()
