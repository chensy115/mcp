"""Single MCP server plus the common registration boundary for all tools."""

from __future__ import annotations

from functools import wraps
from typing import Callable, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from settings import MCP_SERVER_NAME


mcp = MCPServer(MCP_SERVER_NAME)


_CallableT = TypeVar("_CallableT", bound=Callable)


def mcp_tool() -> Callable[[_CallableT], _CallableT]:
    """Register a read-only tool and map business errors to MCP ToolError."""

    def decorator(function: _CallableT) -> _CallableT:
        @wraps(function)
        def protocol_function(*args, **kwargs):
            result = function(*args, **kwargs)
            if isinstance(result, dict) and result.get("status") == "error":
                raise ToolError(str(result.get("message") or "Tool 调用失败"))
            return result

        mcp.tool(
            annotations=ToolAnnotations(
                read_only_hint=True,
                destructive_hint=False,
                idempotent_hint=True,
                open_world_hint=False,
            )
        )(protocol_function)
        return function

    return decorator
