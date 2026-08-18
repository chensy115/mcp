import asyncio
import unittest

import mcp_server


class SmokeTests(unittest.TestCase):
    def test_server_registers_nineteen_tools(self):
        tools = asyncio.run(mcp_server.mcp.list_tools())
        self.assertEqual(len(tools), 19)


if __name__ == "__main__":
    unittest.main()
