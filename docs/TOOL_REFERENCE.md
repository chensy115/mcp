# Tool 接口参考

本文记录 Acmezone Data MCP 当前 19 个 Tool 的用途、参数和数据来源，用作接口基线。

> 当前源码中的 `@mcp_tool()` 函数签名和 docstring 仍是最终权威来源。重构不得无意改变这些接口。

## 通用约定

- ASIN 输入会去除首尾空白并转换为大写。
- 月份格式为 `YYYY-MM`。
- `order` 支持 `asc` 和 `desc`。
- 枚举、月份格式和数量上下限会直接发布在 MCP 输入 Schema 中。
- Tool 返回结构化对象，使用 `status` 表示 `success` 或 `not_found`；业务错误在 MCP 协议层标记为 Tool Error。
- Excel 数据以只读方式读取。
- 财务数据库以 SQLite 只读模式连接。
- 数据源时间统一按 `Asia/Shanghai` 表示。

## Tool 清单

| Tool | 参数 | 数据源 | 主要用途 |
|---|---|---|---|
| `get_sales_history` | `asin`，`start_month=""`，`end_month=""` | `sales_data.xlsx` | 查询父或子 ASIN 的月度实际销量和预测销量 |
| `get_current_sales` | `asin` | `sales.xlsx` | 查询父或子 ASIN 的当前销售记录 |
| `get_inventory` | `asin` | `inventory.xlsx` | 查询父或子 ASIN 的当前库存记录 |
| `search_product` | `query`，`limit=20` | `sales.xlsx` | 按品名、父 ASIN、子 ASIN或 MSKU 查找产品 |
| `get_inventory_value` | `asin` | `inventory_value.xlsx` | 查询 FBA、海外仓和国内库存数量及金额 |
| `get_finance_history` | `parent_asin`，`start_month=""`，`end_month=""` | `finance_profit.db` | 查询父 ASIN 的历史月度财务数据 |
| `get_finance_ranking` | `metric`、月份范围、`aggregation`、`order`、`limit`、`category` | `finance_profit.db` | 在数据库中聚合并排名全部父 ASIN |
| `get_product_catalog_summary` | `top_n=20` | `sales.xlsx` | 统计当前产品目录规模、缺失值和重复情况 |
| `get_product_overview` | `parent_asin`，`forecast_months=6` | 四类业务数据源 | 汇总单个父 ASIN 的销售、库存、预测和最新财务快照 |
| `compare_product_overviews` | `parent_asins`，`forecast_months=6` | 四类业务数据源 | 一次比较 2～20 个父 ASIN 的经营概况 |
| `get_data_source_status` | 无 | 全部数据源 | 检查文件可用状态、更新时间和最新财务月份 |
| `get_data_quality_report` | 无 | 全部数据源 | 独立检查各源的缺字段、空值、重复值和月份断档 |
| `get_sales_ranking` | `metric="今日销量"`，`order="desc"`，`limit=20` | `sales.xlsx` | 按当前销售指标进行子 ASIN/MSKU 行级排名 |
| `get_sales_trend_ranking` | `target_month=""`，`comparison="mom"`，`metric="change_amount"`，`order="desc"`，`limit=20` | `sales_data.xlsx` | 按父 ASIN 排名已结束月份的销量变化 |
| `get_inventory_ranking` | `metric="海外总金额"`，`order="desc"`，`limit=20` | `inventory_value.xlsx` | 按库存数量或金额进行子 ASIN/MSKU 行级排名 |
| `get_replenishment_forecast` | `asin`，`start_month=""`，`end_month=""` | `sales_data.xlsx` | 查询数据截止月份之后的未来月度预测 |
| `get_parent_children` | `parent_asin` | `sales.xlsx` | 查询父 ASIN 下的子 ASIN 和 MSKU |
| `get_product_batch` | `asins`，`datasets=None` | 三份当前数据 Excel | 一次批量查询最多 20 个父或子 ASIN |
| `filter_products` | `metric`，`operator`，`value`，可选第二条件、排序和数量 | `sales.xlsx`、`inventory_value.xlsx` | 按一个或两个经营指标筛选当前产品 |

## 历史销量和预测

### `get_sales_history`

查询父 ASIN 或子 ASIN 的月度数据。`start_month` 和 `end_month` 可选。

当前分类规则：

- 截至上一个完整月份的数据标记为实际销量 `actual`。
- 当前月份及之后的数据标记为预测销量 `forecast`。

该 Tool 不进行同比、环比、趋势判断或预测合理性分析。

### `get_replenishment_forecast`

返回公司时区当前未完整月份及之后的预测月份。文件修改时间仅作为新鲜度信息，不参与实际/预测划分。输入父 ASIN 时可能包含多个子 ASIN，Tool 不自动聚合。

## 当前销售排名

`get_sales_ranking` 支持以下 `metric`：

```text
目标销量
今日销量
环比昨日
今日销售额
今日单价
昨日销量
昨日销售额
昨日单价
上周同日销量
可售库存
可售天数
大类排名
小类排名
```

`limit` 最终限制在 1～100。

## 销售趋势排行

`get_sales_trend_ranking` 按父 ASIN 汇总并比较两个已结束月份的销量。`target_month` 留空时使用数据中最新的已结束月份；不能选择当前月或未来月份。

`comparison` 支持：

- `mom`：与上一个月比较；
- `yoy`：与上年同月比较。

`metric="change_amount"` 按销量增减数排行；`metric="change_rate"` 按变化比例排行。对比月份销量为 0 时变化率无定义，该父 ASIN 不参加变化率排行。返回变化金额、变化率、匹配行数和有效数值覆盖，不自动判断变化好坏。

## 库存排名

`get_inventory_ranking` 支持的主要指标包括：

```text
FBA在途、FBA库存、FBA总量、FBA总金额
西邮库存、西邮库存金额
LNK总量、LNK总金额
海外总量、海外总金额
国内库存总数、国内库存金额
惠安、泉州、杰戈的在途/库存数量和金额
```

`limit` 最终限制在 1～100。完整允许字段以当前源码中的 `allowed_metrics` 为准。

## 批量查询

`get_product_batch` 的 `asins` 可以是字符串或字符串数组，一次最多查询 20 个 ASIN。

`datasets` 支持：

```text
current_sales
inventory
inventory_value
```

不填写 `datasets` 时默认返回以上三类数据。输入父 ASIN 时可能匹配多条子 ASIN/MSKU 记录。

## 产品总览

`get_product_overview` 用一次调用汇总一个父 ASIN 的当前经营快照，适合先看全貌，再调用明细 Tool 下钻。`forecast_months` 支持 1～24，默认返回未来 6 个月。

返回内容包括：

- 子 ASIN 和 MSKU 清单；
- 当前销售的安全求和字段及按销售额/销量重新计算的单价；
- 各库存数量和金额字段分别汇总，不把合计字段与组成字段再次相加；
- 未来月度预测汇总和缺失预测的产品数；
- 最近一个有数据月份的主要财务指标；
- 每个数据源的成功状态及明确的数据缺口。

部分数据源缺失时仍返回已有数据，并在 `data_gaps` 中说明缺口。该 Tool 只做数据汇总，不自动判断缺货、积压或经营风险。

销售、库存、预测和财务分别按各自数据源中的现有记录计算，不使用其中一张表的子 ASIN 清单过滤其他表。预测数据可能为了保留历史销量而包含已下架产品，因此各部分返回的匹配数量可以不同，这不视为数据异常。

### `compare_product_overviews`

一次接受 2～20 个不同的父 ASIN，复用单产品总览口径并返回适合横向比较的精简结果。为控制返回量，不重复返回完整子 ASIN/MSKU 明细；需要明细时再调用 `get_product_overview` 或 `get_parent_children`。

## 数据质量报告

`get_data_quality_report` 对五个数据源分别进行只读检查：

- 必要字段和关键身份字段空值；
- 重复表头、子 ASIN、MSKU 和父子 ASIN 组合；
- 历史销量与财务报表月份断档；
- 财务同一报表月份下重复父 ASIN；
- 每个来源的行数、唯一父/子 ASIN 数和更新时间。

各数据源独立检查，不比较不同表的子 ASIN 数量，也不会把预测表中的历史下架产品当成异常。样例列表最多返回 20 条，工具不修改源文件。

## 产品筛选

`filter_products` 第一条件必填：

```text
metric + operator + value
```

第二条件可选：

```text
second_metric + second_operator + second_value
```

支持的比较操作：

| operator | 含义 |
|---|---|
| `gt` | 大于 |
| `gte` | 大于等于 |
| `lt` | 小于 |
| `lte` | 小于等于 |
| `eq` | 等于 |
| `ne` | 不等于 |

`order_by` 不填写时使用第二筛选字段；没有第二条件时使用第一筛选字段。`limit` 最终限制在 1～200。

该 Tool 只筛选和排序，不自动把产品判断为积压、缺货或其他经营风险。

## 财务数据

`get_finance_history` 只接受父 ASIN。如果用户提供的是品名、MSKU 或子 ASIN，应先调用 `search_product` 找到父 ASIN。

### `get_finance_ranking`

跨全部父 ASIN 执行一次数据库聚合和排序，用于回答“哪个产品最高/最低”。金额和数量字段支持月份范围求和；比例、客单价、单件 FBA fee 和资产收益率只允许单月排行。`aggregation="auto"` 会自动选择安全口径，单月指标未提供月份时使用最新报表月份。

支持按 `category` 精确筛选，`limit` 限制在 1～100。返回父 ASIN、品名、品类、指标值、实际参与月份数及起止月份。排行后可用 `get_finance_history` 下钻单个父 ASIN。

主要返回字段包括：

- 销售额、销量和客单价
- 利润额和利润率
- 退货率和退货金额
- 广告、促销、采购、物流和 FBA 费用
- 仓储费和海外仓仓储费
- 品类和资产收益率

财务月份来自数据库报表记录，不使用数据库文件修改时间代替财务数据截止月份。

## 重构兼容性要求

重构前后必须保持：

- 已发布的 19 个 Tool 名称保持稳定。
- 参数名称、类型、默认值不变。
- 错误条件和关键错误信息不变。
- 返回字段及数据层级不变。
- 排名和筛选顺序不变。
- 数据源读取权限不变。

