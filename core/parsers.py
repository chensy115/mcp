"""Value parsers shared by MCP tools."""

import re


def parse_month_header(value):
    """
    将 Excel 月份表头转换成 YYYY-MM。

    例如：
    22年1月   -> 2022-01
    23年12月  -> 2023-12
    2024年1月 -> 2024-01
    """
    if value is None:
        return None

    text = str(value).strip()

    match = re.fullmatch(r"(\d{2}|\d{4})年(\d{1,2})月", text)

    if not match:
        return None

    year = int(match.group(1))
    month = int(match.group(2))

    if year < 100:
        year += 2000

    if not 1 <= month <= 12:
        return None

    return f"{year:04d}-{month:02d}"


def normalize_sales(value):
    """把 Excel 中的销量转换为数字。"""
    if value is None or value == "":
        return 0

    if isinstance(value, (int, float)):
        return value

    text = str(value).replace(",", "").strip()

    try:
        number = float(text)

        if number.is_integer():
            return int(number)

        return number

    except ValueError:
        # A malformed non-empty cell is unknown data, not a real zero.
        return None


def serialize_excel_value(value):
    """把 Excel 单元格转换成适合 MCP 返回的基础数据类型。"""

    if value is None:
        return None

    if isinstance(value, (str, int, float, bool)):
        return value

    return str(value)


def parse_sort_number(value):
    """
    将 Excel 单元格转换成用于排序的数字。

    只用于 MCP 内部排序，不修改最终返回的原始值。
    """

    if value is None:
        return None

    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()

    if text in ("", "-", "--", "N/A", "n/a"):
        return None

    text = (
        text
        .replace(",", "")
        .replace("$", "")
        .replace("%", "")
        .strip()
    )

    negative = (
        text.startswith("(")
        and text.endswith(")")
    )

    if negative:
        text = "-" + text[1:-1].strip()

    try:
        return float(text)
    except ValueError:
        return None


def compare_filter_value(
    actual_value,
    operator: str,
    target_value
) -> bool:
    """
    数字条件比较辅助函数。

    支持：
    gt  >
    gte >=
    lt  <
    lte <=
    eq  ==
    ne  !=
    """

    actual = parse_sort_number(actual_value)
    target = parse_sort_number(target_value)

    if actual is None or target is None:
        return False

    if operator == "gt":
        return actual > target

    if operator == "gte":
        return actual >= target

    if operator == "lt":
        return actual < target

    if operator == "lte":
        return actual <= target

    if operator == "eq":
        return actual == target

    if operator == "ne":
        return actual != target

    return False
