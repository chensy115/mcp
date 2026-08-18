# MCP 文档同步维护规则

## 目的

确保 Acmezone Data MCP 的代码、接口文档和员工使用文档保持一致。后续新增、删除或修改 Tool 时，如果文档没有同步更新，自动测试应当失败并指出缺失内容。

## 唯一功能依据

以下内容按优先级作为事实来源：

1. `mcp_server.py` 实际注册的 Tool；
2. Tool 发布的名称、输入 Schema、输出 Schema 和注解；
3. `tests/tool_registry_baseline.json` 保存的已批准接口基线；
4. `tools/*.py` 中的函数签名和 docstring。

文档不能反过来覆盖代码事实。代码和文档不一致时，应先确认功能变更是否经过批准，再决定更新基线、代码或文档。

## 功能变更时必须检查的文档

| 文件 | 维护内容 |
|---|---|
| `README.md` | 当前 Tool 数量、模块数量、功能概览和项目文档入口 |
| `docs/TOOL_REFERENCE.md` | 完整 Tool 名称、参数、数据源、限制和业务口径 |
| `docs/ARCHITECTURE.md` | Tool 模块、注册流程、当前接口基线和验证方式 |
| `docs/员工使用指南.md` | 新员工最常用场景和标准问法 |
| `docs/员工使用手册-完整参考.md` | 全部 Tool 对照、详细场景、注意事项和错误处理 |
| `docs/REFACTOR_PLAN.md` | 保留历史重构基线；新增功能应记录为重构完成后的演进 |

历史工作进度汇报原则上不因后续功能变化而改写；如当天仍在持续工作，可以补充当日新增事项。新的阶段应创建新的日期汇报文件。

## 自动检查

在项目根目录运行：

```text
python scripts/check_documentation_consistency.py
```

完整回归运行：

```text
python -m unittest discover -s tests -v
```

一致性检查当前验证：

- 实际注册 Tool 与 `tests/tool_registry_baseline.json` 名称和数量一致；
- `docs/TOOL_REFERENCE.md` 包含完整 Tool 清单；
- 完整员工手册包含完整 Tool 对照表；
- README、Tool 参考和架构文档声明当前 Tool 数量；
- 架构文档列出全部已注册 Tool 模块；
- 快速指南能够链接到完整参考手册；
- 本维护规则文件存在。

## 变更流程

1. 修改或新增 Tool 代码及测试；
2. 运行原有测试，确认功能行为；
3. 如果接口变更已经批准，更新 `tests/tool_registry_baseline.json`；
4. 更新 Tool 接口参考和架构文档；
5. 更新员工快速指南和完整参考手册中的对应场景；
6. 运行文档一致性检查；
7. 运行完整测试；
8. 记录变更日期、影响范围和验证结果。

## 完成标准

功能变更只有同时满足以下条件才算完成：

- 新功能代码和测试通过；
- Tool 接口基线经过确认；
- 技术文档已更新；
- 员工使用文档已更新；
- 文档一致性检查通过；
- 完整回归测试通过。

自动检查只能发现 Tool 清单和数量等结构性遗漏。业务解释、示例话术和数据口径是否正确，仍需开发人员和业务负责人共同复核。

