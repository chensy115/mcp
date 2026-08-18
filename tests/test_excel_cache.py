import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

from repositories.excel_repo import (
    clear_workbook_cache,
    get_workbook_cache_stats,
    load_workbook_snapshot,
)


class ExcelCacheTests(unittest.TestCase):
    def setUp(self):
        clear_workbook_cache()

    def test_unchanged_workbook_reuses_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.xlsx"
            workbook = Workbook()
            workbook.active.title = "Sheet1"
            workbook.active.append(["父ASIN", "子ASIN"])
            workbook.save(path)
            workbook.close()

            first = load_workbook_snapshot(str(path), "Sheet1")
            second = load_workbook_snapshot(str(path), "Sheet1")

            self.assertIs(first, second)
            self.assertEqual(
                get_workbook_cache_stats(),
                {"entries": 1, "hits": 1, "misses": 1},
            )

    def test_file_change_invalidates_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.xlsx"
            workbook = Workbook()
            workbook.active.title = "Sheet1"
            workbook.active.append(["父ASIN", "子ASIN"])
            workbook.save(path)
            workbook.close()

            first = load_workbook_snapshot(str(path), "Sheet1")

            workbook = load_workbook(path)
            workbook["Sheet1"].append(["PARENT", "CHILD"])
            workbook.save(path)
            workbook.close()

            second = load_workbook_snapshot(str(path), "Sheet1")

            self.assertIsNot(first, second)
            self.assertEqual(
                list(second["Sheet1"].iter_rows(min_row=2, values_only=True)),
                [("PARENT", "CHILD")],
            )
            self.assertEqual(get_workbook_cache_stats()["misses"], 2)


if __name__ == "__main__":
    unittest.main()
