"""Shared validation and business-calendar helpers."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from settings import COMPANY_TIMEZONE


def month_range_error(start_month: str = "", end_month: str = "") -> str | None:
    """Return a user-facing error for an invalid YYYY-MM range."""

    for field_name, value in (("start_month", start_month), ("end_month", end_month)):
        if not value:
            continue
        try:
            parsed = datetime.strptime(value, "%Y-%m")
        except (TypeError, ValueError):
            return f"{field_name} 格式必须为有效的 YYYY-MM"
        if parsed.strftime("%Y-%m") != value:
            return f"{field_name} 格式必须为有效的 YYYY-MM"

    if start_month and end_month and start_month > end_month:
        return "start_month 不能晚于 end_month"

    return None


def current_business_month() -> str:
    """Return the current month in the configured company timezone."""

    return datetime.now(ZoneInfo(COMPANY_TIMEZONE)).strftime("%Y-%m")
