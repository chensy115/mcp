import asyncio
import hashlib
import json
import unittest
from pathlib import Path

import mcp_server


ROOT = Path(__file__).resolve().parents[1]


class ToolRegistryTests(unittest.TestCase):
    def test_tool_surface_matches_pre_refactor_baseline(self):
        baseline = json.loads(
            (ROOT / "tests" / "tool_registry_baseline.json").read_text(
                encoding="utf-8"
            )
        )
        tools = asyncio.run(mcp_server.mcp.list_tools())
        payload = sorted(
            (
                tool.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=False,
                )
                for tool in tools
            ),
            key=lambda item: item["name"],
        )
        raw = json.dumps(
            payload,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()

        self.assertEqual(len(tools), baseline["tool_count"])
        self.assertEqual(
            sorted(tool.name for tool in tools), baseline["tool_names"]
        )
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            baseline["tool_surface_sha256"],
        )


if __name__ == "__main__":
    unittest.main()
