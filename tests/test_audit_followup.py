#!/usr/bin/env python3
"""审计跟进回归：导入 id XSS、缓存边界、版本缓存、审计日志与命令引用。"""
import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
import urllib.error
import warnings
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_baton as agy  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _cred_payload(aid: str) -> dict:
    return {"version": 1, "accounts": [{
        "id": aid, "email": "x@example.com",
        "credential": {"token": {"access_token": "ya29.x", "refresh_token": "1//x"}},
    }]}


class ImportIdValidationTest(unittest.TestCase):
    def test_rejects_ids_that_break_inline_event_context(self):
        for aid in ("x');window.__xss=1;//", "x\" onmouseover=1", "x\\y",
                    "x<y", "x\x00y", "x\x1fy", "x\u2028y"):
            with self.subTest(aid=aid):
                with self.assertRaises(ValueError):
                    agy.import_store_payload(agy.empty_store(), _cred_payload(aid))

    def test_accepts_existing_safe_id_shapes(self):
        for aid in ("a1", "1234567890", "email:x@example.com", "sub-1_2.3"):
            with self.subTest(aid=aid):
                store = agy.empty_store()
                out = agy.import_store_payload(store, _cred_payload(aid))
                self.assertEqual(out["added"], ["x@example.com"])
                self.assertIn(aid, store["accounts"])


class FrontendEscapeContractTest(unittest.TestCase):
    def test_dynamic_inline_values_use_jsarg_and_shell_quote(self):
        utils = (ROOT / "agy_baton/web/js/10_utils.js").read_text("utf-8")
        dash = (ROOT / "agy_baton/web/js/40_dashboard.js").read_text("utf-8")
        actions = (ROOT / "agy_baton/web/js/80_actions.js").read_text("utf-8")
        self.assertIn("function jsArg", utils)
        self.assertIn("function shQuote", utils)
        self.assertIn("copySwitchCmd(email)", utils)
        self.assertIn("shQuote(email)", utils)
        self.assertIn("moveAccount(' + jsArg(a.id)", dash)
        self.assertIn("toggleAcctSel(' + jsArg(a.id)", dash)
        self.assertIn("copyCmd(' + jsArg('agy --conversation ' + shQuote(c.id))", dash)
        self.assertIn("rpResume(' + jsArg(c.id)", actions)
        # 导出默认不含凭据；两个 UI 入口必须显式表明是否要凭据。
        self.assertIn("api('/api/export?creds='", utils)
        self.assertIn("api('/api/export?creds=1')", dash)
        # 旧写法（把 HTML 转义后的值直接塞进 JS 单引号）必须绝迹。
        for src in (dash, actions):
            self.assertNotRegex(src, r"onclick=.*esc\(")
            self.assertNotRegex(src, r"onchange=.*esc\(")


class AuditP1ContractTest(unittest.TestCase):
    def test_dashboard_health_and_export_contracts(self):
        dash = (ROOT / "agy_baton/web/js/40_dashboard.js").read_text("utf-8")
        utils = (ROOT / "agy_baton/web/js/10_utils.js").read_text("utf-8")
        # 健康环不能再把 agy 不可用 / 需重登 / 过期 / 无额度数据算成 ok。
        eco = dash.split("const ecoCls", 1)[1].split("const ecoBuckets", 1)[0]
        self.assertIn("agy_eligible === false", eco)
        self.assertIn("requires_reauth", eco)
        self.assertIn("a.expired", eco)
        self.assertIn("'off'", eco)
        # 选号必须优先用后端族级推荐；没有模型明细时回退到额度池，而不是显示 0%。
        self.assertIn("pickPools(a)", dash)
        self.assertIn("bestOverall", dash)
        # 外链只允许 HTTPS，且新窗口必须 noopener。
        self.assertIn("/^https:\\/\\//i.test(url)", utils)
        actions = (ROOT / "agy_baton/web/js/80_actions.js").read_text("utf-8")
        self.assertIn("noopener", actions)
        # 导出三态：取消不下载；仅元数据和含凭据都是显式按钮。
        self.assertIn("function exportAccounts", utils)
        self.assertIn("exportDownload(false)", utils)
        self.assertIn("exportDownload(true)", utils)
        self.assertNotIn("confirm('导出完整账号库", utils)

    def test_i18n_license_and_short_key_guard(self):
        utils = (ROOT / "agy_baton/web/js/10_utils.js").read_text("utf-8")
        self.assertIn("Antigravity-Manager (CC BY-NC-SA 4.0)", utils)
        self.assertNotIn("Antigravity-Manager (MIT)", utils)
        self.assertIn("key.length < 2 && text !== key", utils)
        # 重复定义 _fmt_tokens 会让「看起来有的格式化」实际被后者覆盖，必须只有一个。
        util_py = (ROOT / "agy_baton/util.py").read_text("utf-8")
        self.assertEqual(util_py.count("def _fmt_tokens("), 1)


class RequestLogPrefilterTest(unittest.TestCase):
    def test_old_transcripts_are_not_parsed(self):
        import tempfile as _tempfile
        with _tempfile.TemporaryDirectory(prefix="agy-baton-req-prefilter-") as td:
            root = Path(td)
            conv = root / "conversations"
            conv.mkdir()
            calls = []

            def fake_load(path):
                calls.append(os.path.basename(path))
                return []

            for name, age in (("old", 10 * 86400), ("recent", 0)):
                (conv / (name + ".db")).write_bytes(b"x")
                tpath = root / "brain" / name / ".system_generated" / "logs" / "transcript_full.jsonl"
                tpath.parent.mkdir(parents=True)
                tpath.write_text("{}\n", "utf-8")
                ts = time.time() - age
                os.utime(tpath, (ts, ts))
            orig_dirs, orig_load = agy._agy_conv_dirs, agy._load_agy_conv_requests
            agy._agy_conv_dirs = lambda: [str(conv)]
            agy._load_agy_conv_requests = fake_load
            try:
                out = agy.agy_request_log(days=1, page=1, size=10)
            finally:
                agy._agy_conv_dirs, agy._load_agy_conv_requests = orig_dirs, orig_load
            self.assertTrue(out["ok"])
            self.assertEqual(calls, ["recent.db"])


class CacheBoundTest(unittest.TestCase):
    def setUp(self):
        self._orig_usage = (agy._AGY_USAGE_FILE_CACHE, agy._AGY_USAGE_AGG)
        self._orig_limits = (agy._AGY_USAGE_CACHE_MAX_FILES, agy._AGY_USAGE_CACHE_MAX_EVENTS)
        self._orig_req = agy._REQ_FILE_CACHE
        self._orig_req_limit = agy._REQ_CACHE_MAX_FILES

    def tearDown(self):
        agy._AGY_USAGE_FILE_CACHE, agy._AGY_USAGE_AGG = self._orig_usage
        agy._AGY_USAGE_CACHE_MAX_FILES, agy._AGY_USAGE_CACHE_MAX_EVENTS = self._orig_limits
        agy._REQ_FILE_CACHE = self._orig_req
        agy._REQ_CACHE_MAX_FILES = self._orig_req_limit

    def test_usage_file_cache_keeps_newest_and_caps_events(self):
        agy._AGY_USAGE_CACHE_MAX_FILES = 2
        agy._AGY_USAGE_CACHE_MAX_EVENTS = 2
        agy._AGY_USAGE_FILE_CACHE = {
            "/old": (1, 0, {"events": [(1, "m"), (2, "m"), (3, "m")]}),
            "/mid": (2, 0, {"events": [(1, "m"), (2, "m"), (3, "m")]}),
            "/new": (3, 0, {"events": [(1, "m"), (2, "m"), (3, "m")]}),
        }
        agy._trim_usage_file_cache()
        self.assertEqual(set(agy._AGY_USAGE_FILE_CACHE), {"/mid", "/new"})
        for path in ("/mid", "/new"):
            events = agy._AGY_USAGE_FILE_CACHE[path][2]["events"]
            self.assertEqual(len(events), 2)
            self.assertEqual(events[-1][0], 3)

    def test_request_file_cache_keeps_newest(self):
        agy._REQ_CACHE_MAX_FILES = 2
        agy._REQ_FILE_CACHE = {
            "/old": (((1, 0), None), [{"i": 1}]),
            "/mid": (((2, 0), None), [{"i": 2}]),
            "/new": (((3, 0), None), [{"i": 3}]),
        }
        agy._trim_req_file_cache()
        self.assertEqual(set(agy._REQ_FILE_CACHE), {"/mid", "/new"})


class AgyVersionCacheTest(unittest.TestCase):
    def test_binary_newer_than_cache_invalidates_version(self):
        with tempfile.TemporaryDirectory(prefix="agy-baton-version-") as td:
            cache_dir = Path(td)
            static = cache_dir / "agy-version"
            static.write_text("1.5.15", "utf-8")
            now = time.time()
            os.utime(static, (now, now))  # TTL 内；失效必须由 binary mtime 触发
            binary = cache_dir / "agy"
            binary.write_text("#!/bin/sh\necho 1.5.20\n", "utf-8")
            binary.chmod(0o755)
            os.utime(binary, (now + 5, now + 5))
            with mock.patch("agy_baton.state.CACHE_DIR", cache_dir), \
                 mock.patch("agy_baton.quota.shutil.which", return_value=str(binary)), \
                 mock.patch("agy_baton.quota.subprocess.run",
                            return_value=mock.Mock(stdout="1.5.20\n", stderr="")):
                self.assertEqual(agy.agy_version(), "1.5.20")
            self.assertEqual(static.read_text("utf-8").strip(), "1.5.20")

    def test_launcher_target_mtime_invalidates_cache(self):
        with tempfile.TemporaryDirectory(prefix="agy-baton-version-") as td:
            root = Path(td)
            cache_dir = root / "cache"
            cache_dir.mkdir()
            static = cache_dir / "agy-version"
            static.write_text("1.5.15", "utf-8")
            now = time.time()
            os.utime(static, (now, now))  # TTL 内；失效必须由启动器目标 mtime 触发
            target = root / "libexec" / "agy" / "agy"
            target.parent.mkdir(parents=True)
            target.write_text("#!/bin/sh\necho 1.5.20\n", "utf-8")
            target.chmod(0o755)
            os.utime(target, (now + 5, now + 5))
            launcher = root / "bin" / "agy"
            launcher.parent.mkdir()
            launcher.write_text("#!/bin/sh\nexec %s \"$@\"\n" % target, "utf-8")
            launcher.chmod(0o755)
            os.utime(launcher, (now, now))
            with mock.patch("agy_baton.state.CACHE_DIR", cache_dir), \
                 mock.patch("agy_baton.state.HOME", root), \
                 mock.patch("agy_baton.quota.shutil.which", return_value=str(launcher)), \
                 mock.patch("agy_baton.quota.subprocess.run",
                            return_value=mock.Mock(stdout="1.5.20\n", stderr="")):
                candidates = agy.quota._agy_binary_candidates()
                self.assertIn(target, candidates)
                self.assertEqual(agy.agy_version(), "1.5.20")
            self.assertEqual(static.read_text("utf-8").strip(), "1.5.20")

    def test_default_libexec_candidate_when_launcher_missing(self):
        with tempfile.TemporaryDirectory(prefix="agy-baton-version-") as td:
            root = Path(td)
            cache_dir = root / "cache"
            cache_dir.mkdir()
            static = cache_dir / "agy-version"
            static.write_text("1.5.15", "utf-8")
            now = time.time()
            os.utime(static, (now, now))
            target = root / ".local" / "libexec" / "agy" / "agy"
            target.parent.mkdir(parents=True)
            target.write_text("#!/bin/sh\necho 1.5.21\n", "utf-8")
            target.chmod(0o755)
            os.utime(target, (now + 5, now + 5))
            with mock.patch("agy_baton.state.CACHE_DIR", cache_dir), \
                 mock.patch("agy_baton.state.HOME", root), \
                 mock.patch("agy_baton.quota.shutil.which", return_value=None), \
                 mock.patch("agy_baton.quota.subprocess.run",
                            return_value=mock.Mock(stdout="1.5.21\n", stderr="")):
                self.assertIn(target, agy.quota._agy_binary_candidates())
                self.assertEqual(agy.agy_version(), "1.5.21")
            self.assertEqual(static.read_text("utf-8").strip(), "1.5.21")

    def test_corrupt_cache_does_not_break_version_lookup(self):
        with tempfile.TemporaryDirectory(prefix="agy-baton-version-") as td:
            cache_dir = Path(td)
            static = cache_dir / "agy-version"
            static.write_bytes(b"\xff\xfe not utf8")
            binary = cache_dir / "agy"
            binary.write_text("#!/bin/sh\necho 1.5.20\n", "utf-8")
            binary.chmod(0o755)
            with mock.patch("agy_baton.state.CACHE_DIR", cache_dir), \
                 mock.patch("agy_baton.quota.shutil.which", return_value=str(binary)), \
                 mock.patch("agy_baton.quota.subprocess.run",
                            return_value=mock.Mock(stdout="1.5.20\n", stderr="")):
                self.assertEqual(agy.agy_version(), "1.5.20")
            self.assertEqual(static.read_text("utf-8").strip(), "1.5.20")


class Round2HardeningTest(unittest.TestCase):
    def test_http_json_closes_http_error_response(self):
        fp = io.BytesIO(b'{"error": {"message": "bad"}}')
        err = urllib.error.HTTPError(
            "https://oauth2.googleapis.com/token", 400, "Bad Request", {}, fp)
        with mock.patch.object(err, "close", wraps=err.close) as close_spy, \
             mock.patch("agy_baton.net._OPENER.open", side_effect=err), \
             warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            status, body = agy.http_json("https://oauth2.googleapis.com/token", {})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["message"], "bad")
        self.assertEqual(close_spy.call_count, 1)
        self.assertFalse(any(issubclass(w.category, ResourceWarning) for w in caught))

    def test_pyproject_and_cli_entry_point_match_version(self):
        pyproject = ROOT / "pyproject.toml"
        self.assertTrue(pyproject.is_file())
        text = pyproject.read_text(encoding="utf-8")
        self.assertIn('name = "agy-baton"', text)
        self.assertIn("dependencies = []", text)
        self.assertIn('agy-baton = "agy_baton.cli_main:main"', text)
        self.assertIn('agy-switch = "agy_baton.cli_main:main"', text)
        self.assertIn('attr = "agy_baton.state.VERSION"', text)
        buf = io.StringIO()
        with mock.patch("agy_baton.accounts.secure_paths"), \
             contextlib.redirect_stdout(buf):
            self.assertEqual(agy._cli_main.main(["version"]), 0)
        self.assertIn(agy.VERSION, buf.getvalue())

    def test_web_ui_contrast_i18n_and_modal_a11y_contracts(self):
        dash = (ROOT / "agy_baton" / "web" / "js" / "40_dashboard.js").read_text(encoding="utf-8")
        utils = (ROOT / "agy_baton" / "web" / "js" / "10_utils.js").read_text(encoding="utf-8")
        actions = (ROOT / "agy_baton" / "web" / "js" / "80_actions.js").read_text(encoding="utf-8")
        modal = (ROOT / "agy_baton" / "web" / "js" / "90_modal.js").read_text(encoding="utf-8")
        self.assertIn("Current is best overall", dash)
        self.assertIn("当前已是综合最佳", dash)
        btn_block = dash.split("const recPanel =")[1].split("</button>")[0]
        self.assertNotIn('class="muted"', btn_block)
        self.assertIn("c.steps + ' steps · session '", dash)
        self.assertIn('<div class="t" data-no-i18n>', dash)
        self.assertIn('<span data-no-i18n>\' + esc(greetingName)', dash)
        self.assertIn('.mt,.mc,[data-no-i18n]', utils)
        self.assertIn('<span class="t" data-no-i18n>', actions)
        self.assertIn('aria-modal="true"', modal)
        self.assertIn("e.key === 'Escape'", modal)


if __name__ == "__main__":
    unittest.main()
