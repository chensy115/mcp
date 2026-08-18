"""Data-source metadata and company-time conversion helpers."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from settings import COMPANY_TIMEZONE


def get_source_metadata(file_path: str) -> dict:
    """
    返回数据源文件元信息。
    时间统一转换为公司业务时区 UTC+8。
    """

    filename = os.path.basename(file_path)

    try:
        modified_timestamp = os.path.getmtime(file_path)

        company_tz = ZoneInfo(COMPANY_TIMEZONE)

        modified_dt = datetime.fromtimestamp(
            modified_timestamp,
            tz=company_tz
        )

        return {
            "source": filename,
            "source_file_modified_at": modified_dt.strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "source_timezone": COMPANY_TIMEZONE,
            "data_as_of_date": modified_dt.strftime("%Y-%m-%d"),
            "source_age_days": max(
                0,
                (datetime.now(company_tz).date() - modified_dt.date()).days,
            ),
        }

    except OSError:
        return {
            "source": filename,
            "source_file_modified_at": None,
            "source_timezone": COMPANY_TIMEZONE,
            "data_as_of_date": None,
            "source_age_days": None,
        }


def utc_text_to_company_time(value):
    """
    将财务数据库中按 UTC 保存的时间文本
    转换为公司业务时区 Asia/Shanghai。
    """

    if not value:
        return None

    try:
        utc_dt = datetime.strptime(
            value,
            "%Y-%m-%d %H:%M:%S"
        ).replace(
            tzinfo=ZoneInfo("UTC")
        )

        company_dt = utc_dt.astimezone(
            ZoneInfo(COMPANY_TIMEZONE)
        )

        return company_dt.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

    except (ValueError, TypeError):
        return value
