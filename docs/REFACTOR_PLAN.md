# Acmezone Data MCP 模块化重构计划

## 文档状态

- 制定日期：2026-08-17
- 当前状态：两阶段重构及线上容器验证全部完成
- 重构基线：原单文件 `mcp_server.py` 约 4,154 行；当前入口文件 23 行
- 初始重构 Tool 数量：14；当前 Tool 数量：19

## 当前进度

- 已保存重构前源码和 SHA-256。
- 已集中路径、工作表、时区、Host 和 Port 配置。
- 当前已拆分 Core、唯一 MCPServer 和 8 个 Tool 模块。
- 14 个 Tool 的完整 MCP Surface 哈希与重构前一致。
- 14 个 Tool 使用真实 NAS 数据的完整返回字典全部匹配。
- 15 组参数校验和错误响应全部匹配。
- 新入口已在本机成功启动并监听 8000。
- Repository 第二阶段已完成并通过本地真实 NAS 数据回归。
- NAS 容器重启和客户端线上验证已由用户确认通过。

## 目标

将当前单文件 MCP 服务拆分为配置、Core、Repository 和 Tool 模块，降低新增数据源和 Tool 时的维护成本。

本次重构的首要原则是：

> 只改变代码位置和内部依赖，不改变任何客户端可观察到的行为。

## 必须保持不变的外部契约

- MCP Server 名称继续使用 `Acmezone Data MCP`。
- 仍使用 Streamable HTTP。
- 容器内仍监听 `0.0.0.0:8000`。
- 14 个 Tool 的名称不变。
- Tool 参数、类型和默认值不变。
- 返回字段、数据层级、错误条件和关键错误信息不变。
- Excel 继续只读打开。
- SQLite 继续使用 `mode=ro`。
- 现有 WorkBuddy、MCP Inspector 和其他客户端不需要调整调用方式。

## 重构前结构

```text
mcp/
├─ mcp_server.py
├─ requirements.txt
└─ Dockerfile
```

当前所有配置、辅助函数、数据访问逻辑、Tool 注册和服务启动均位于 `mcp_server.py`。

## 目标结构

```text
mcp/
├─ mcp_server.py
├─ settings.py
├─ requirements.txt
├─ Dockerfile
├─ README.md
│
├─ core/
│  ├─ __init__.py
│  ├─ server.py
│  ├─ metadata.py
│  ├─ parsers.py
│  └─ schemas.py
│
├─ repositories/
│  ├─ __init__.py
│  ├─ excel_repo.py
│  ├─ sales_repo.py
│  ├─ inventory_repo.py
│  └─ finance_repo.py
│
├─ tools/
│  ├─ __init__.py
│  ├─ products.py
│  ├─ sales.py
│  ├─ inventory.py
│  ├─ finance.py
│  ├─ forecast.py
│  ├─ batch.py
│  └─ system.py
│
├─ tests/
│  ├─ test_tool_registry.py
│  ├─ test_parsers.py
│  └─ test_smoke.py
│
└─ docs/
   ├─ TOOL_REFERENCE.md
   ├─ REFACTOR_PLAN.md
   └─ ARCHITECTURE.md          # 重构完成后补充/定稿
```

## 依赖规则

允许的依赖方向：

```text
mcp_server
    ↓
tools
    ↓
repositories
    ↓
core / settings
```

约束：

- `settings.py` 不导入项目内其他模块。
- `core` 不导入 `tools`。
- `repositories` 不导入 `tools` 或 MCP Server。
- `tools` 负责 MCP 接口和返回结构。
- `repositories` 负责读取 Excel/SQLite，不负责注册 Tool。
- 禁止通过双向导入解决共享逻辑，避免循环依赖。

## 文件职责

### `settings.py`

集中保存当前硬编码配置：

- MCP Server 名称
- `/storage` 下的数据文件路径
- `/finance/finance_profit.db`
- 工作表名称
- `Asia/Shanghai` 时区
- 服务 Host 和 Port

第一轮只集中常量，不同时改成环境变量。

### Core

| 文件 | 内容 |
|---|---|
| `core/server.py` | 创建唯一的 `MCPServer` 实例 |
| `core/metadata.py` | `get_source_metadata`、`utc_text_to_company_time` |
| `core/parsers.py` | `parse_month_header`、`normalize_sales`、`serialize_excel_value`、`parse_sort_number`、`compare_filter_value` |
| `core/schemas.py` | `INVENTORY_VALUE_REQUIRED_HEADERS`、`FINANCE_FIELDS` |

迁移辅助函数时复制当前实现，不重新设计算法。`get_source_metadata` 当前对 `OSError` 的容错必须保留。

### Tool 模块

| 文件 | Tool |
|---|---|
| `tools/products.py` | `search_product`、`get_product_catalog_summary`、`get_parent_children` |
| `tools/sales.py` | `get_sales_history`、`get_current_sales`、`get_sales_ranking` |
| `tools/inventory.py` | `get_inventory`、`get_inventory_value`、`get_inventory_ranking` |
| `tools/finance.py` | `get_finance_history` |
| `tools/forecast.py` | `get_replenishment_forecast` |
| `tools/batch.py` | `get_product_batch`、`filter_products` |
| `tools/system.py` | `get_data_source_status` |

`mcp_server.py` 必须显式导入全部 Tool 模块，使模块中的 `@mcp.tool()` 完成注册。

### Repository

Repository 已在 Tool 文件稳定搬迁并通过线上第一阶段验证后完成抽取。

- `sales_repo.py`：读取 `sales.xlsx` 和 `sales_data.xlsx`。
- `inventory_repo.py`：读取 `inventory.xlsx` 和 `inventory_value.xlsx`。
- `finance_repo.py`：只读查询 `finance_profit.db`。

Repository 返回原始业务记录；Tool 继续负责当前 MCP 返回结构，防止抽象数据层时改变外部接口。

## Docker 约束

当前 NAS 存储挂载已经确认：

| NAS 目录或文件 | 容器路径 | 权限 |
|---|---|---|
| `共享文件夹/docker1/AcmezoneWeb/mcp` | `/app` | 读写 |
| `共享文件夹/docker1/AcmezoneWeb/backend/app/finance_profit.db` | `/finance/finance_profit.db` | 只读 |
| `共享文件夹/docker1/AcmezoneWeb/data` | `/storage` | 只读 |

因此：

- 新建的 `core/`、`tools/`、`repositories/` 会随整个项目目录自动出现在 `/app`。
- 不需要为每个 Python 文件增加独立挂载。
- 当前 Dockerfile 可以继续只负责安装依赖。
- 必须保留 `/app` 整目录挂载，否则镜像本身不包含源代码。
- 数据和财务挂载继续保持只读。

## 实施阶段

### 阶段 0：建立重构基线

- [x] 保存当前 `mcp_server.py` 的可恢复备份。
- [x] 记录源文件哈希或备份时间。
- [x] 保存当前 `tools/list` 结果。
- [x] 确认 Tool 数量为 14。
- [x] 选择一个真实父 ASIN 和一个真实子 ASIN 作为回归样本。
- [x] 保存 14 个 Tool 的代表性响应。
- [x] 记录当前三份 Excel/数据库的更新时间，避免测试期间源数据变化造成误判。

### 阶段 1：创建目录骨架

- [x] 创建 `core/`、`repositories/`、`tools/` 和 `tests/`。
- [x] 创建各目录的 `__init__.py`。
- [x] 不修改现有 `mcp_server.py`。
- [x] 验证原服务仍可启动。

### 阶段 2：集中配置

- [x] 创建 `settings.py`。
- [x] 迁移所有文件路径和工作表名称。
- [x] 迁移 Server 名称、时区、Host 和 Port。
- [x] 搜索并移除源码后段的重复硬编码路径。
- [x] 验证全部 14 个 Tool。

### 阶段 3：迁移 Core

- [x] 迁移元数据与时区函数。
- [x] 迁移解析和数字比较函数。
- [x] 迁移 Excel 批量读取辅助函数。
- [x] 迁移固定表头及财务字段定义。
- [x] 为解析函数补充单元测试。
- [x] 确认算法和异常行为未改变。

### 阶段 4：拆分 MCP Server

- [x] 创建 `core/server.py`。
- [x] 保持 Server 名称为 `Acmezone Data MCP`。
- [x] 让旧 `mcp_server.py` 临时从 `core.server` 导入唯一 `mcp` 实例。
- [x] 验证服务启动和 Tool 注册。

### 阶段 5：逐组迁移 Tool

按以下顺序，每完成一组就启动并回归测试：

- [x] `tools/products.py`
- [x] `tools/sales.py`
- [x] `tools/inventory.py`
- [x] `tools/finance.py`
- [x] `tools/forecast.py`
- [x] `tools/batch.py`
- [x] `tools/system.py`

迁移要求：只搬函数和修正 import，不优化内部读取逻辑。

### 阶段 6：全量兼容性验证

- [x] `tools/list` 仍为 14 个 Tool。
- [x] Tool 名称和输入 Schema 与基线一致。
- [x] 参数类型和默认值一致。
- [x] 正常响应的字段、层级和排序一致。
- [x] 空参数和非法参数的错误响应一致。
- [x] WorkBuddy 或 MCP Inspector 实际客户端调用通过（用户确认）。
- [x] NAS 容器重启通过。

### 阶段 7：抽取 Repository

- [x] 抽取 `sales_repo.py`。
- [x] 回归所有依赖销售数据的 Tool。
- [x] 抽取 `inventory_repo.py`。
- [x] 回归所有依赖库存数据的 Tool。
- [x] 抽取 `finance_repo.py`。
- [x] 回归财务与数据源状态 Tool。
- [x] 确认 Excel 和 SQLite 仍为只读。

### 阶段 8：文档和部署收尾

- [x] 更新 README 为最终目录结构。
- [x] 编写/定稿 `docs/ARCHITECTURE.md`。
- [x] 更新 Tool 接口文档。
- [ ] 记录实际 NAS 端口映射。
- [x] 评估并锁定核心运行依赖版本。
- [x] 完成最终容器重启和客户端验证。

## 重构完成后的功能演进

- 在初始 14 个 Tool 基础上新增产品总览、产品对比、销量趋势排行、财务排行和数据质量报告 5 个 Tool。
- Tool 模块由 7 个增加为 8 个，新增 `tools/overview.py`。
- 当前 19 个 Tool 的接口基线保存在 `tests/tool_registry_baseline.json`。
- 已增加文档一致性脚本和自动测试，功能变更时同步检查技术文档和员工使用文档。

## 回归测试矩阵

每个 Tool 至少覆盖：

1. 一个正常的真实数据输入。
2. 一个空参数或格式错误输入。
3. 一个不存在但格式合法的 ASIN。
4. 有排序或数量限制的 Tool，覆盖边界值。
5. 有月份范围的 Tool，覆盖合法范围和开始月份晚于结束月份。

重点额外验证：

- 父 ASIN 与子 ASIN 匹配结果是否一致。
- 月份实际/预测分类是否一致。
- `search_product` 的相关度和返回顺序是否一致。
- 排名中的空值处理是否一致。
- `filter_products` 的双条件连接和排序是否一致。
- 财务报表无数据月份是否仍按当前方式返回。

## 回滚方案

每个阶段都必须保持可独立回滚：

- 阶段 1～3 失败：恢复原始 `mcp_server.py`，新增模块不会被导入，不影响旧服务。
- 阶段 4～5 失败：恢复原始入口文件并重启容器。
- Repository 阶段失败：让对应 Tool 恢复使用迁移前的直接读取逻辑。
- 回滚后重新检查 Tool 数量和代表性响应。

如果后续建立 Git 仓库，应按阶段单独提交，禁止把全部重构压成一个无法局部回退的大提交。

## 本次重构不包含

- Tool 改名或参数调整。
- 返回结构重新设计。
- 销量、预测、排序或筛选算法优化。
- Excel 迁移 MySQL。
- 缓存机制。
- Bearer Token、OAuth 或其他认证。
- 异步并发改造。
- 业务字段改名。
- 在拆文件的同时进行全文件格式化。

以上能力应在模块化重构完成并稳定后，作为独立变更实施。

## 完成定义

同时满足以下条件才视为重构完成：

- 目标目录结构落地。
- 14 个 Tool 完整注册且兼容基线。
- 所有数据源继续只读访问。
- NAS 容器可以重启并持续提供服务。
- WorkBuddy 和 MCP Inspector 不需要修改调用配置。
- README、Tool 参考和架构文档与最终代码一致。

