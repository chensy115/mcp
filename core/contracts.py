"""Machine-readable contracts shared by MCP tools."""

from __future__ import annotations

from typing import Annotated, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field


class ToolResponse(BaseModel):
    """Common response envelope while preserving tool-specific extra fields."""

    model_config = ConfigDict(extra="allow")
    status: Literal["success", "not_found", "error"]


NonEmptyText: TypeAlias = Annotated[str, Field(min_length=1, max_length=128)]
OptionalText: TypeAlias = Annotated[str, Field(max_length=128)]
MonthText: TypeAlias = Annotated[
    str,
    Field(pattern=r"^(?:|\d{4}-(?:0[1-9]|1[0-2]))$"),
]
SortOrder: TypeAlias = Literal["asc", "desc"]
FilterOperator: TypeAlias = Literal["gt", "gte", "lt", "lte", "eq", "ne"]
OptionalFilterOperator: TypeAlias = FilterOperator | Literal[""]
SearchLimit: TypeAlias = Annotated[int, Field(ge=1, le=100)]
RankingLimit: TypeAlias = Annotated[int, Field(ge=1, le=100)]
FilterLimit: TypeAlias = Annotated[int, Field(ge=1, le=200)]
OverviewForecastMonths: TypeAlias = Annotated[int, Field(ge=1, le=24)]
FinanceAggregation: TypeAlias = Literal["auto", "sum", "single_month"]

ParentAsinList: TypeAlias = Annotated[
    list[NonEmptyText],
    Field(min_length=2, max_length=20),
]
SalesTrendComparison: TypeAlias = Literal["mom", "yoy"]
SalesTrendMetric: TypeAlias = Literal["change_amount", "change_rate"]

DatasetName: TypeAlias = Literal[
    "current_sales", "inventory", "inventory_value"
]

SalesRankingMetric: TypeAlias = Literal[
    "目标销量", "今日销量", "环比昨日", "今日销售额", "今日单价",
    "昨日销量", "昨日销售额", "昨日单价", "上周同日销量", "可售库存",
    "可售天数", "大类排名", "小类排名",
]

FinanceRankingMetric: TypeAlias = Literal[
    "销售额$", "销量", "利润额$", "退货金额$", "亚马逊扣费后金额$",
    "广告费$", "折扣活动金额$", "采购成本 $", "物流成本$", "FBA fee$",
    "仓储费$", "海外仓仓储费", "客单价$", "FBA fee", "利润率", "退货率",
    "广告占比", "折扣活动占比", "采购成本占比", "物流成本占比",
    "FBA fee 占比", "仓储费占比", "资产收益率",
]

InventoryMetric: TypeAlias = Literal[
    "FBA在途", "FBA库存", "FBA总量", "FBA总金额",
    "西邮库存", "西邮库存金额", "LNK总量", "LNK总金额",
    "海外总量", "海外总金额", "国内库存总数", "国内库存金额",
    "惠安在途数量", "惠安库存数量", "泉州在途数量", "泉州库存数量",
    "杰戈在途数量", "杰戈库存数量", "惠安在途金额", "惠安库存金额",
    "泉州在途金额", "泉州库存金额", "杰戈在途金额", "杰戈库存金额",
]

ProductFilterMetric: TypeAlias = Literal[
    "目标销量", "今日销量", "环比昨日", "今日销售额", "今日单价",
    "昨日销量", "昨日销售额", "昨日单价", "上周同日销量", "可售库存",
    "可售天数", "FBA在途", "FBA库存", "FBA总量", "FBA总金额",
    "西邮库存", "西邮库存金额", "LNK总量", "LNK总金额", "海外总量",
    "海外总金额", "国内库存总数", "国内库存金额", "惠安在途数量",
    "惠安库存数量", "泉州在途数量", "泉州库存数量", "杰戈在途数量",
    "杰戈库存数量", "惠安在途金额", "惠安库存金额", "泉州在途金额",
    "泉州库存金额", "杰戈在途金额", "杰戈库存金额",
]
