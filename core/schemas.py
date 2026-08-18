"""Expected workbook headers and finance field mappings."""


INVENTORY_VALUE_REQUIRED_HEADERS = (
    "品名",
    "父ASIN",
    "子ASIN",
    "MSKU",
    "FBA在途",
    "FBA库存",
    "FBA总量",
    "FBA总金额",
    "西邮库存",
    "西邮库存金额",
    "LNK总量",
    "LNK总金额",
    "海外总量",
    "海外总金额",
    "惠安在途金额",
    "惠安库存金额",
    "泉州在途金额",
    "泉州库存金额",
    "杰戈在途金额",
    "杰戈库存金额",
    "国内库存金额",
    "惠安在途数量",
    "惠安库存数量",
    "泉州在途数量",
    "泉州库存数量",
    "杰戈在途数量",
    "杰戈库存数量",
    "国内库存总数",
)


FINANCE_ADDITIVE_RANKING_FIELDS = {
    "销售额$": "sales_amount",
    "销量": "sales_quantity",
    "利润额$": "profit_amount",
    "退货金额$": "return_amount",
    "亚马逊扣费后金额$": "amazon_net_amount",
    "广告费$": "ad_spend",
    "折扣活动金额$": "promotion_amount",
    "采购成本 $": "purchase_cost",
    "物流成本$": "logistics_cost",
    "FBA fee$": "fba_fee_amount",
    "仓储费$": "storage_fee",
    "海外仓仓储费": "overseas_storage_rent",
}


FINANCE_SINGLE_MONTH_RANKING_FIELDS = {
    "客单价$": "unit_price",
    "FBA fee": "fba_fee_per_unit",
    "利润率": "profit_margin",
    "退货率": "return_rate",
    "广告占比": "ad_ratio",
    "折扣活动占比": "promotion_ratio",
    "采购成本占比": "purchase_cost_ratio",
    "物流成本占比": "logistics_cost_ratio",
    "FBA fee 占比": "fba_fee_ratio",
    "仓储费占比": "storage_fee_ratio",
    "资产收益率": "asset_return_rate",
}


FINANCE_RANKING_FIELDS = {
    **FINANCE_ADDITIVE_RANKING_FIELDS,
    **FINANCE_SINGLE_MONTH_RANKING_FIELDS,
}


FINANCE_FIELDS = (
    ("父ASIN", "parent_asin"),
    ("品名", "product_name"),
    ("销售额$", "sales_amount"),
    ("销量", "sales_quantity"),
    ("客单价$", "unit_price"),
    ("FBA fee", "fba_fee_per_unit"),
    ("利润额$", "profit_amount"),
    ("利润率", "profit_margin"),
    ("退货率", "return_rate"),
    ("广告占比", "ad_ratio"),
    ("折扣活动占比", "promotion_ratio"),
    ("采购成本占比", "purchase_cost_ratio"),
    ("物流成本占比", "logistics_cost_ratio"),
    ("FBA fee 占比", "fba_fee_ratio"),
    ("退货金额$", "return_amount"),
    ("亚马逊扣费后金额$", "amazon_net_amount"),
    ("仓储费占比", "storage_fee_ratio"),
    ("广告费$", "ad_spend"),
    ("折扣活动金额$", "promotion_amount"),
    ("采购成本 $", "purchase_cost"),
    ("物流成本$", "logistics_cost"),
    ("FBA fee$", "fba_fee_amount"),
    ("仓储费$", "storage_fee"),
    ("海外仓仓储费", "overseas_storage_rent"),
    ("品类", "category"),
    ("资产收益率", "asset_return_rate"),
)
