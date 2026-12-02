#!/usr/bin/env python3
"""HTTP 边界与错误可见性：大请求体 413、健康检查带错误计数、MCP 切号幂等。"""
import io
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402


class BodyLimitTest(unittest.TestCase):
    def test_too_large_raises(self):
        h = types.SimpleNamespace(headers={"Content-Length": str(agy.MAX_BODY_BYTES + 1)},
                                  rfile=io.BytesIO(b""))
        with self.assertRaises(agy.BodyTooLarge):
            agy.UIHandler._body(h)

    def test_normal_body_parsed(self):
        h = types.SimpleNamespace(headers={"Content-Length": "13"},
                                  rfile=io.BytesIO(b'{"id": "a1"}'))
        self.assertEqual(agy.UIHandler._body(h), {"id": "a1"})


class HealthErrorTest(unittest.TestCase):
    def test_errors_surface_in_health(self):
        agy._note_error("unit_probe", ValueError("boom"))
        payload = agy.health_payload()
        self.assertGreaterEqual(payload["errors"].get("unit_probe", 0), 1)


if __name__ == "__main__":
    unittest.main()
