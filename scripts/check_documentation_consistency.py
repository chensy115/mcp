"""Check that user-facing documentation matches the registered MCP tools."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mcp_server  # noqa: E402


TOOL_ROW_PATTERN = re.compile(
    r"^\|[^\n]*`((?:get|search|filter|compare)_[a-z0-9_]+)`[^\n]*\|",
    re.MULTILINE,
)
TOOL_IMPORT_PATTERN = re.compile(r"^import tools\.([a-z][a-z0-9_]*)", re.MULTILINE)

FULL_TOOL_LIST_DOCS = (
    Path("docs/TOOL_REFERENCE.md"),
    Path("docs/员工使用手册-完整参考.md"),
)


def _read(relative_path: Path | str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def registered_tool_names() -> list[str]:
    tools = asyncio.run(mcp_server.mcp.list_tools())
    return sorted(tool.name for tool in tools)


def registered_tool_modules() -> list[str]:
    entrypoint = _read("mcp_server.py")
    return sorted(set(TOOL_IMPORT_PATTERN.findall(entrypoint)))


def documented_tool_names(relative_path: Path | str) -> list[str]:
    return sorted(set(TOOL_ROW_PATTERN.findall(_read(relative_path))))


def collect_issues() -> list[str]:
    issues: list[str] = []
    actual_tools = registered_tool_names()
    actual_tool_set = set(actual_tools)
    tool_count = len(actual_tools)
    modules = registered_tool_modules()
    module_count = len(modules)

    baseline = json.loads(_read("tests/tool_registry_baseline.json"))
    if baseline.get("tool_count") != tool_count:
        issues.append(
            "tests/tool_registry_baseline.json tool_count="
            f"{baseline.get('tool_count')}，实际注册数量={tool_count}"
        )
    if set(baseline.get("tool_names", [])) != actual_tool_set:
        issues.append("tests/tool_registry_baseline.json 的 Tool 名称与实际注册不一致")

    for relative_path in FULL_TOOL_LIST_DOCS:
        documented = set(documented_tool_names(relative_path))
        missing = sorted(actual_tool_set - documented)
        extra = sorted(documented - actual_tool_set)
        if missing or extra:
            issues.append(
                f"{relative_path.as_posix()} Tool 清单不一致；"
                f"缺少={missing or '无'}；多余={extra or '无'}"
            )

    count_markers = {
        Path("README.md"): f"{tool_count} 个 Tool",
        Path("docs/TOOL_REFERENCE.md"): f"当前 {tool_count} 个 Tool",
        Path("docs/员工使用手册-完整参考.md"): f"{tool_count} 个 Tool 对照表",
        Path("docs/ARCHITECTURE.md"): f"当前 Tool 数量：{tool_count}",
    }
    for relative_path, marker in count_markers.items():
        if marker not in _read(relative_path):
            issues.append(f"{relative_path.as_posix()} 缺少当前数量标记：{marker}")

    architecture = _read("docs/ARCHITECTURE.md")
    module_marker = f"注册 {module_count} 个 Tool 模块"
    if module_marker not in architecture:
        issues.append(f"docs/ARCHITECTURE.md 缺少模块数量标记：{module_marker}")
    for module in modules:
        if f"{module}.py" not in architecture:
            issues.append(f"docs/ARCHITECTURE.md 未列出 tools/{module}.py")

    quick_guide = _read("docs/员工使用指南.md")
    full_manual_link = "(员工使用手册-完整参考.md)"
    if full_manual_link not in quick_guide:
        issues.append("docs/员工使用指南.md 缺少完整参考手册链接")
    if not (ROOT / "docs" / "员工使用手册-完整参考.md").is_file():
        issues.append("员工使用手册-完整参考.md 不存在")

    maintenance_doc = ROOT / "docs" / "DOCUMENTATION_MAINTENANCE.md"
    if not maintenance_doc.is_file():
        issues.append("缺少 docs/DOCUMENTATION_MAINTENANCE.md")

    return issues


def main() -> int:
    issues = collect_issues()
    if issues:
        print("Documentation consistency check: FAILED")
        for issue in issues:
            print(f"- {issue}")
        return 1

    print(
        "Documentation consistency check: OK "
        f"({len(registered_tool_names())} tools, "
        f"{len(registered_tool_modules())} modules)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

