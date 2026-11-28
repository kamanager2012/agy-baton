#!/usr/bin/env python3
"""中英文国际化：语言优先级、帮助、状态行与设置校验。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class LocalizationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_store_path = agy.STORE_PATH
        self.old_lang = agy.CLI_LANG
        agy.STORE_PATH = Path(self.tmp.name) / "accounts.json"
        agy.CLI_LANG = "zh"

    def tearDown(self):
        agy.STORE_PATH = self.old_store_path
        agy.CLI_LANG = self.old_lang
        self.tmp.cleanup()

    def test_language_precedence(self):
        self.assertEqual(agy.resolve_cli_language([]), "zh")
        agy.STORE_PATH.write_text(json.dumps({"settings": {"language": "en"}}), "utf-8")
        self.assertEqual(agy.resolve_cli_language([]), "en")
        self.assertEqual(agy.resolve_cli_language(["--lang", "zh", "status"]), "zh")
        self.assertEqual(agy.resolve_cli_language(["--lang=en", "status"]), "en")
        agy.STORE_PATH.write_text("bad json", "utf-8")
        self.assertEqual(agy.resolve_cli_language([]), "zh")

    def test_help_is_localized(self):
        agy.CLI_LANG = "en"
        help_en = agy.build_parser().format_help()
        self.assertIn("One-click account switching", help_en)
        self.assertIn("Current status", help_en)
        self.assertNotIn("订阅账号一键切换", help_en)
        agy.CLI_LANG = "zh"
        help_zh = agy.build_parser().format_help()
        self.assertIn("订阅账号一键切换", help_zh)
        self.assertIn("当前状态", help_zh)

    def test_statusline_is_localized(self):
        agy.CLI_LANG = "en"
        self.assertEqual(agy.statusline_text({"active": False}), "● No account selected")
        text = agy.statusline_text({
            "active": True, "email": "user@example.com",
            "bucket": {"label": "5h", "remaining": 50},
            "today_tokens": 1000, "today_cost": 1.25, "auto_switch": True,
        })
        self.assertIn("Today 1.0k tok", text)
        self.assertIn("Auto-switch on", text)

    def test_language_setting_validation(self):
        self.assertEqual(agy.load_settings({"settings": {"language": "en"}})["language"], "en")
        self.assertEqual(agy.load_settings({"settings": {"language": "fr"}})["language"], "zh")
        with self.assertRaises(ValueError):
            agy._coerce_setting("language", "fr")

    def test_english_catalog_has_no_chinese(self):
        for key, value in agy.CLI_EN.items():
            self.assertFalse(any("\u4e00" <= ch <= "\u9fff" for ch in value), key)


if __name__ == "__main__":
    unittest.main()
