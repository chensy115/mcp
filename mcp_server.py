"""Acmezone Data MCP process entry point."""

from core.server import mcp
from settings import MCP_HOST, MCP_PORT

# Importing tool modules registers their @mcp.tool decorated functions.
import tools.products  # noqa: F401
import tools.sales  # noqa: F401
import tools.inventory  # noqa: F401
import tools.finance  # noqa: F401
import tools.forecast  # noqa: F401
import tools.batch  # noqa: F401
import tools.system  # noqa: F401
import tools.overview  # noqa: F401


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host=MCP_HOST,
        port=MCP_PORT,
        stateless_http=True,
        json_response=True,
    )
