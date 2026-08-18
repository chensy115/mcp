import asyncio
import unittest

from mcp.server.mcpserver.exceptions import ToolError

import mcp_server


class ToolContractTests(unittest.TestCase):
    def test_all_tools_publish_structured_readonly_contracts(self):
        tools = asyncio.run(mcp_server.mcp.list_tools())
        self.assertEqual(len(tools), 19)
        for tool in tools:
            self.assertIsNotNone(tool.output_schema, tool.name)
            self.assertIsNotNone(tool.annotations, tool.name)
            self.assertTrue(tool.annotations.read_only_hint, tool.name)
            self.assertFalse(tool.annotations.destructive_hint, tool.name)

    def test_ranking_schema_exposes_enum_and_limit_bounds(self):
        tools = asyncio.run(mcp_server.mcp.list_tools())
        tool = next(item for item in tools if item.name == "get_sales_ranking")
        metric = tool.input_schema["properties"]["metric"]
        limit = tool.input_schema["properties"]["limit"]
        self.assertIn("今日销量", metric["enum"])
        self.assertEqual(limit["minimum"], 1)
        self.assertEqual(limit["maximum"], 100)

    def test_new_tool_schemas_publish_business_bounds(self):
        tools = asyncio.run(mcp_server.mcp.list_tools())
        comparison = next(item for item in tools if item.name == "compare_product_overviews")
        parent_asins = comparison.input_schema["properties"]["parent_asins"]
        self.assertEqual(parent_asins["minItems"], 2)
        self.assertEqual(parent_asins["maxItems"], 20)

        trend = next(item for item in tools if item.name == "get_sales_trend_ranking")
        comparison_type = trend.input_schema["properties"]["comparison"]
        metric = trend.input_schema["properties"]["metric"]
        self.assertEqual(comparison_type["enum"], ["mom", "yoy"])
        self.assertEqual(metric["enum"], ["change_amount", "change_rate"])

    def test_business_error_is_protocol_tool_error(self):
        with self.assertRaises(ToolError):
            asyncio.run(
                mcp_server.mcp.call_tool(
                    "search_product",
                    {"query": ""},
                )
            )


if __name__ == "__main__":
    unittest.main()

