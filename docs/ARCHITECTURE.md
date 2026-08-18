# Acmezone Data MCP 架构

## 文档状态

- 更新日期：2026-08-18
- 当前阶段：两阶段模块化重构完成
- 验证状态：NAS 容器重启及客户端线上调用已通过

## 当前结构

```text
mcp/
├─ mcp_server.py              # 进程入口和Tool模块加载
├─ settings.py                # 路径、工作表、时区和监听配置
├─ core/
│  ├─ server.py               # 唯一MCPServer实例
│  ├─ metadata.py             # 数据源时间和UTC+8转换
│  ├─ parsers.py              # 月份、销量和排序数字解析
│  └─ schemas.py              # 固定表头与财务字段
├─ repositories/
│  ├─ excel_repo.py           # Excel只读加载和Worksheet Snapshot
│  ├─ sales_repo.py           # 销售工作簿入口
│  ├─ inventory_repo.py       # 库存工作簿入口
│  └─ finance_repo.py         # SQLite只读查询
├─ tools/
│  ├─ products.py
│  ├─ sales.py
│  ├─ inventory.py
│  ├─ finance.py
│  ├─ forecast.py
│  ├─ batch.py
│  ├─ system.py
│  └─ overview.py
├─ tests/                     # 接口、Core和Repository测试
├─ scripts/                   # 可重复使用的重构前后对比脚本
└─ docs/
```

## 运行流程

```text
MCP客户端
    ↓ Streamable HTTP
mcp_server.py
    ↓ 注册 8 个 Tool 模块
tools/*
    ↓ 请求原始数据
repositories/*
    ↓ 只读访问
Excel / SQLite
```

`mcp_server.py` 导入全部 Tool 模块。模块加载时，函数上的 `@mcp_tool()` 装饰器通过统一协议边界注册到 `core.server.mcp`。所有模块必须使用同一个 MCPServer 实例。

## 模块边界

### Entry Point

`mcp_server.py` 只负责导入唯一 MCPServer、注册 Tool 模块和启动 Streamable HTTP 服务，不包含业务查询或数据读取实现。

### Settings

`settings.py` 是运行配置的唯一来源，包括 MCP Server 名称、数据文件路径、工作表名称、公司时区、Host 和 Port。为了保证兼容性，当前值仍与重构前完全相同，尚未引入环境变量。

### Core

Core 提供与数据源和具体 Tool 无关的公共能力：

- `server.py`：唯一 Server 实例。
- `metadata.py`：数据文件修改时间和财务上传时间转换。
- `parsers.py`：Excel 值、月份和排序数字解析。
- `schemas.py`：库存必要表头和财务字段映射。

Core 不导入 Repository 或 Tool。

### Repositories

Repository 是所有直接数据访问的唯一位置：

- `excel_repo.py` 使用 openpyxl 只读打开工作簿，将指定工作表物化为 `WorksheetSnapshot`，然后立即关闭源工作簿。
- `sales_repo.py` 暴露历史销量和当前销售工作簿入口。
- `inventory_repo.py` 暴露当前库存和库存金额工作簿入口。
- `finance_repo.py` 统一使用 SQLite `mode=ro`，负责历史财务和最新报表 SQL。

Snapshot 保留 Tool 当前使用的 `sheetnames`、工作表索引和 `iter_rows` 读取契约。Snapshot 使用线程安全的进程内 LRU 缓存，缓存键包含文件路径、工作表、文件大小和纳秒级修改时间；源文件变化后自动重新读取。缓存最多保留 8 个工作表快照。

Repository 只返回原始行或工作表 Snapshot，不构造 MCP 成功/错误响应，也不进行经营判断。

### Tools

Tool 模块负责：

- MCP 接口名称、参数和 docstring。
- 输入与业务字段校验。
- 查询结果筛选、排序和聚合。
- 保持现有 MCP 返回结构和错误文案。

Tool 不再直接导入 openpyxl，也不直接建立 SQLite 连接或执行 SQL。

## 数据源与权限

| 容器路径 | 类型 | 权限 |
|---|---|---|
| `/storage/sales_data.xlsx` | 历史销量和预测 | 只读 |
| `/storage/sales.xlsx` | 当前销售 | 只读 |
| `/storage/inventory.xlsx` | 当前库存 | 只读 |
| `/storage/inventory_value.xlsx` | 库存数量与金额 | 只读 |
| `/finance/finance_profit.db` | 历史财务 | SQLite `mode=ro` |

源码目录由 NAS 整目录挂载到 `/app`，因此模块拆分不改变容器挂载方式。

## 兼容性保障

- 当前 Tool 数量：19。
- 当前完整 Tool Surface SHA-256：`2255e822f18f7d8c82603a640fafa193f4fba6d427a9306cf478896963f92420`。
- `tests/test_tool_registry.py` 比较 Tool 名称、描述和输入 Schema。
- `tests/test_repositories.py` 验证 Excel Snapshot 和财务只读查询。
- 初始模块化重构以 14 个 Tool 为兼容基线，真实 NAS 数据脚本逐一比较了重构前后的 14 个完整返回字典。
- 重构完成后新增 5 个 Tool，当前 19 个 Tool 的完整接口由 `tests/tool_registry_baseline.json` 固化。
- 错误响应脚本比较 15 组参数校验和错误结果。

## 文档一致性

- `scripts/check_documentation_consistency.py` 比较实际注册 Tool、接口基线和面向员工的完整 Tool 清单。
- `tests/test_documentation_consistency.py` 将文档检查接入完整 `unittest` 回归。
- 新增、删除、改名或调整 Tool 时，必须同步更新接口参考、架构文档和员工使用文档。
- 具体流程参阅 `docs/DOCUMENTATION_MAINTENANCE.md`。

任何后续架构调整都必须继续通过这些兼容性检查。
