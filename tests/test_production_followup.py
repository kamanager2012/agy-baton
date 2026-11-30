#!/usr/bin/env python3
"""0.24.0 生产加固回归：多窗口续接、额度阈值触发、刷新退避、备份保留、解析信号、CSP。"""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def _make_store():
    store = agy.empty_store()
    acct = {"id": "a1", "email": "a@example.com", "name": "a@example.com",
            "credential": {"token": {"access_token": "x", "refresh_token": "r",
                                     "expiry": 4102444800}},
            "sub": "a1"}
    store["accounts"]["a1"] = acct
    store["active"] = "a1"
    return store


def _make_conv(directory: Path, name: str, project: str, mtime: float) -> Path:
    path = directory / (name + ".db")
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE trajectory_metadata_blob(data BLOB)")
        conn.execute("INSERT INTO trajectory_metadata_blob(data) VALUES (?)",
                     (b"\x0a$file://" + project.encode(),))
        conn.commit()
    finally:
        conn.close()
    os.utime(path, (mtime, mtime))
    return path


class ConversationResumeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-conv-resume-"))
        self._orig_dirs = agy._agy_conv_dirs
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy._CONV_PROJECT_CACHE.clear()

    def tearDown(self):
        agy._agy_conv_dirs = self._orig_dirs
        agy._CONV_PROJECT_CACHE.clear()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_picks_conversation_of_same_project(self):
        _make_conv(self.tmp, "11111111-1111-1111-1111-111111111111", "/home/u/proj-a", 1000)
        _make_conv(self.tmp, "22222222-2222-2222-2222-222222222222", "/home/u/proj-b", 2000)
        self.assertEqual(agy.conversation_for_cwd("/home/u/proj-a"),
                         "11111111-1111-1111-1111-111111111111")

    def test_subdirectory_matches_project(self):
        _make_conv(self.tmp, "11111111-1111-1111-1111-111111111111", "/home/u/proj-a", 1000)
        self.assertEqual(agy.conversation_for_cwd("/home/u/proj-a/src/pkg"),
                         "11111111-1111-1111-1111-111111111111")

    def test_newest_conversation_wins(self):
        _make_conv(self.tmp, "11111111-1111-1111-1111-111111111111", "/home/u/proj-a", 1000)
        _make_conv(self.tmp, "22222222-2222-2222-2222-222222222222", "/home/u/proj-a", 3000)
        self.assertEqual(agy.conversation_for_cwd("/home/u/proj-a"),
                         "22222222-2222-2222-2222-222222222222")

    def test_unknown_project_returns_empty(self):
        _make_conv(self.tmp, "11111111-1111-1111-1111-111111111111", "/home/u/proj-a", 1000)
        self.assertEqual(agy.conversation_for_cwd("/home/u/other"), "")
        self.assertEqual(agy.conversation_for_cwd(""), "")

    def test_more_specific_ancestor_beats_broad_one(self):
        # 宽泛的上级目录即使更新，也不该盖过更具体的项目目录
        _make_conv(self.tmp, "11111111-1111-1111-1111-111111111111", "/home/u/proj", 3000)
        _make_conv(self.tmp, "22222222-2222-2222-2222-222222222222", "/home/u/proj/src", 1000)
        self.assertEqual(agy.conversation_for_cwd("/home/u/proj/src/pkg"),
                         "22222222-2222-2222-2222-222222222222")

    def test_home_workspace_does_not_shadow(self):
        orig = agy.HOME
        try:
            agy.HOME = Path("/home/u")
            _make_conv(self.tmp, "11111111-1111-1111-1111-111111111111", "/home/u", 3000)
            self.assertEqual(agy.conversation_for_cwd("/home/u/other-project"), "")

            real_home = Path(self.tmp) / "real_home"
            real_home.mkdir()
            sym_home = Path(self.tmp) / "sym_home"
            sym_home.symlink_to(real_home)
            agy.HOME = sym_home
            _make_conv(self.tmp, "22222222-2222-2222-2222-222222222222", str(sym_home), 4000)
            self.assertEqual(agy.conversation_for_cwd(str(sym_home / "other-project")), "")
        finally:
            agy.HOME = orig

    def test_restart_uses_resolved_conversation(self):
        calls = {}
        orig = (agy.agy_pids, agy.agy_tmux_panes, agy.respawn_tmux_pane,
                agy.conversation_for_cwd, agy._pane_cwd)
        try:
            agy.agy_pids = lambda: [4321]
            agy.agy_tmux_panes = lambda: {4321: "%9"}
            agy._pane_cwd = lambda pid: "/home/u/proj-a"
            agy.conversation_for_cwd = lambda cwd: "cid-" + cwd.rsplit("/", 1)[-1]
            agy.respawn_tmux_pane = lambda pane, conversation: calls.setdefault(
                "conv", conversation) or True
            rr = agy.restart_agy_sessions()
            self.assertEqual(calls["conv"], "cid-proj-a")
            self.assertEqual(rr["resolved"], {"4321": "cid-proj-a"})
        finally:
            (agy.agy_pids, agy.agy_tmux_panes, agy.respawn_tmux_pane,
             agy.conversation_for_cwd, agy._pane_cwd) = orig

    def test_explicit_conversation_beats_resolution(self):
        calls = {}
        orig = (agy.agy_pids, agy.agy_tmux_panes, agy.respawn_tmux_pane,
                agy.conversation_for_cwd, agy._pane_cwd)
        try:
            agy.agy_pids = lambda: [4321]
            agy.agy_tmux_panes = lambda: {4321: "%9"}
            agy._pane_cwd = lambda pid: "/home/u/proj-a"
            agy.conversation_for_cwd = lambda cwd: calls.setdefault("scan", cwd) or "wrong"
            agy.respawn_tmux_pane = lambda pane, conversation: calls.setdefault(
                "conv", conversation) or True
            agy.restart_agy_sessions(conversation="given-id")
            self.assertEqual(calls["conv"], "given-id")
            self.assertNotIn("scan", calls)
        finally:
            (agy.agy_pids, agy.agy_tmux_panes, agy.respawn_tmux_pane,
             agy.conversation_for_cwd, agy._pane_cwd) = orig


class QuotaTriggerTest(unittest.TestCase):
    def _quota(self, short_remaining, weekly_remaining):
        buckets = [{"id": "gemini-5h", "label": "Gemini 5 小时", "cadence": "5h",
                    "remaining": short_remaining, "window_minutes": 300},
                   {"id": "gemini-weekly", "label": "Gemini 每周", "cadence": "周",
                    "remaining": weekly_remaining, "window_minutes": 10080}]
        return {"a1": {"groups": [{"name": "Gemini", "buckets": buckets}]}}

    def setUp(self):
        self.store = _make_store()

    def test_short_window_exhausted_and_week_has_room(self):
        ok, _ = agy._active_quota_exhausted(self.store, self._quota(0, 5))
        self.assertTrue(ok)

    def test_short_window_has_room(self):
        ok, _ = agy._active_quota_exhausted(self.store, self._quota(3, 5))
        self.assertFalse(ok)

    def test_single_family_low_is_actionable_and_family_is_reported(self):
        quota = {"a1": {"groups": [
            {"name": "Gemini", "family": "gemini", "buckets": [
                {"id": "gemini-5h", "remaining": 0.0, "cadence": "5h", "window_minutes": 300},
                {"id": "gemini-weekly", "remaining": 0.8, "cadence": "周", "window_minutes": 10080}]},
            {"name": "Claude", "family": "claude", "buckets": [
                {"id": "3p-5h", "remaining": 0.8, "cadence": "5h", "window_minutes": 300},
                {"id": "3p-weekly", "remaining": 0.8, "cadence": "周", "window_minutes": 10080}]},
        ]}}
        ok, _ = agy._active_quota_exhausted(self.store, quota)
        self.assertTrue(ok)
        self.assertEqual(agy._active_quota_family(self.store, quota), "gemini")

    def test_week_also_exhausted_still_switches(self):
        # 周额度耗尽也应尝试换号；目标账号是否有余量由 pick_auto_target 过滤。
        ok, _ = agy._active_quota_exhausted(self.store, self._quota(0, 0))
        self.assertTrue(ok)

    def test_unknown_remaining_is_not_a_signal(self):
        quota = {"a1": {"groups": [{"name": "Gemini", "buckets": [
            {"id": "gemini-5h", "label": "Gemini 5 小时", "cadence": "5h",
             "remaining": None}]}]}}
        ok, _ = agy._active_quota_exhausted(self.store, quota)
        self.assertFalse(ok)

    def test_watch_tick_falls_back_to_quota_signal(self):
        seen = {}
        orig = (agy.get_store, agy.watch_log_tail, agy.cached_quotas,
                agy.quota_stale_ids, agy.auto_switch_react)
        try:
            self.store["settings"] = {"auto_switch": True, "auto_switch_quota": True}
            agy.get_store = lambda: self.store
            agy.watch_log_tail = lambda paths, offsets: []
            agy.cached_quotas = lambda store: self._quota(0, 5)
            agy.quota_stale_ids = lambda store: []
            agy.auto_switch_react = lambda store, **kw: seen.update(kw) or {"action": "switched"}
            result = agy._serve_watch_tick({}, {})
            self.assertEqual(result["action"], "switched")
            self.assertIn("5H", seen["reason"])
        finally:
            (agy.get_store, agy.watch_log_tail, agy.cached_quotas,
             agy.quota_stale_ids, agy.auto_switch_react) = orig

    def test_watch_tick_respects_quota_toggle(self):
        orig = (agy.get_store, agy.watch_log_tail, agy.cached_quotas,
                agy.quota_stale_ids, agy.auto_switch_react)
        try:
            self.store["settings"] = {"auto_switch": True, "auto_switch_quota": False}
            agy.get_store = lambda: self.store
            agy.watch_log_tail = lambda paths, offsets: []
            agy.cached_quotas = lambda store: self._quota(0, 5)
            agy.quota_stale_ids = lambda store: []
            agy.auto_switch_react = lambda *a, **k: {"action": "switched"}
            self.assertIsNone(agy._serve_watch_tick({}, {}))
        finally:
            (agy.get_store, agy.watch_log_tail, agy.cached_quotas,
             agy.quota_stale_ids, agy.auto_switch_react) = orig


class QuotaRefreshBackoffTest(unittest.TestCase):
    def setUp(self):
        self._orig_all = agy.quota_all
        self._orig_state = dict(agy._QUOTA_REFRESH)
        agy._QUOTA_REFRESH.update(running=False, started_at=0.0, fail_streak=0,
                                  retry_not_before=0.0, last_error="")

    def tearDown(self):
        agy.quota_all = self._orig_all
        agy._QUOTA_REFRESH.clear()
        agy._QUOTA_REFRESH.update(self._orig_state)

    def test_failure_sets_exponential_backoff(self):
        def boom(store, force=False):
            raise RuntimeError("quota endpoint down")
        agy.quota_all = boom
        agy._quota_refresh_worker()
        self.assertEqual(agy._QUOTA_REFRESH["fail_streak"], 1)
        self.assertGreater(agy._QUOTA_REFRESH["retry_not_before"], agy.now())
        self.assertIn("quota endpoint down", agy._QUOTA_REFRESH["last_error"])
        # 退避期内不再发起刷新
        self.assertFalse(agy.refresh_quota_in_background())
        agy._quota_refresh_worker()
        self.assertEqual(agy._QUOTA_REFRESH["fail_streak"], 2)

    def test_success_resets_backoff(self):
        agy.quota_all = lambda store, force=False: {}
        agy._QUOTA_REFRESH["fail_streak"] = 3
        agy._QUOTA_REFRESH["retry_not_before"] = agy.now() + 60
        agy._quota_refresh_worker()
        self.assertEqual(agy._QUOTA_REFRESH["fail_streak"], 0)
        self.assertEqual(agy._QUOTA_REFRESH["retry_not_before"], 0.0)


class BackupPruneTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-backup-prune-"))
        self._orig_dir = agy.BACKUP_DIR
        agy.BACKUP_DIR = self.tmp

    def tearDown(self):
        agy.BACKUP_DIR = self._orig_dir
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_keeps_only_newest_archives(self):
        for i in range(12):
            path = self.tmp / ("agy-switch-2026010100%02d.tar.gz" % i)
            path.write_bytes(b"x")
            os.utime(path, (1000 + i, 1000 + i))
        agy._prune_backup_archives(keep=10)
        left = sorted(p.name for p in self.tmp.glob("*.tar.gz"))
        self.assertEqual(len(left), 10)
        # 最旧的两个（mtime 1000/1001）被清掉，最新的保留
        self.assertNotIn("agy-switch-2026010100" + "%02d" % 0 + ".tar.gz", left)
        self.assertNotIn("agy-switch-2026010100" + "%02d" % 1 + ".tar.gz", left)
        self.assertIn("agy-switch-2026010100" + "%02d" % 11 + ".tar.gz", left)


class UsageSignalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-usage-signal-"))
        (self.tmp / "broken.db").write_bytes(b"not a sqlite db")
        self._orig = (agy._agy_conv_dirs, agy.USAGE_CACHE_FILE, agy._AGY_USAGE_FILE_CACHE)
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy.USAGE_CACHE_FILE = self.tmp / "usage-cache.json"
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def tearDown(self):
        agy._agy_conv_dirs, agy.USAGE_CACHE_FILE, agy._AGY_USAGE_FILE_CACHE = self._orig
        agy._AGY_USAGE_AGG.clear()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_failed_file_is_reported(self):
        agy.agy_token_usage(7, force=True)
        stats = agy._LAST_USAGE_STATS
        self.assertGreaterEqual(stats["files_failed"], 1)
        self.assertEqual(stats["files_scanned"], 1)


class UsageEmptyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-usage-empty-"))
        conn = sqlite3.connect(str(self.tmp / "empty.db"))
        conn.execute("CREATE TABLE gen_metadata(idx INTEGER, data BLOB, size INTEGER)")
        conn.execute("CREATE TABLE steps(idx INTEGER, metadata BLOB)")
        conn.execute("CREATE TABLE trajectory_metadata_blob(data BLOB)")
        conn.commit()
        conn.close()
        self._orig = (agy._agy_conv_dirs, agy.USAGE_CACHE_FILE, agy._AGY_USAGE_FILE_CACHE)
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy.USAGE_CACHE_FILE = self.tmp / "usage-cache.json"
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def tearDown(self):
        agy._agy_conv_dirs, agy.USAGE_CACHE_FILE, agy._AGY_USAGE_FILE_CACHE = self._orig
        agy._AGY_USAGE_AGG.clear()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_session_is_not_counted_as_failure(self):
        agy.agy_token_usage(7, force=True)
        stats = agy._LAST_USAGE_STATS
        self.assertEqual(stats["files_failed"], 0)
        self.assertGreaterEqual(stats["files_empty"], 1)


class FrontendContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent.parent
        pkg = root / "agy_switch"
        py = "\n".join(p.read_text("utf-8") for p in sorted(pkg.rglob("*.py")))
        web = "\n".join(
            p.read_text("utf-8")
            for p in sorted((pkg / "web").rglob("*")) if p.is_file())
        cls.src = py + "\n" + web

    def assert_contains(self, needle):
        self.assertTrue(needle in self.src, needle)

    def test_select_all_uses_visible_rows(self):
        self.assert_contains("$$('#page-accounts .acctchk')")
        self.assert_contains('class="acctchk" data-id="')
        self.assertNotIn(".btns button.primary", self.src)

    def test_account_organization_editing_is_wired(self):
        # 账号页工具栏不再放分组/标签筛选；组织信息仍可在账号详情里编辑。
        self.assert_contains("function orgBadges")
        self.assert_contains("async function moveAccount")
        self.assert_contains("async function refreshSelectedQuotas")
        self.assert_contains("async function saveOrganization")
        self.assert_contains('id="groupInput"')
        self.assert_contains("/api/account/update")

    def test_account_cards_use_complete_pool_bars(self):
        # 账号少时模型模式的 2 条模型条信息不如池视图完整，已移除；统一显示 4 条 5H/周池条。
        self.assert_contains("const pools = poolBars(a)")
        self.assert_contains(": quotaValueLine(a) + pools;")
        self.assertNotIn("acctMode", self.src)
        self.assertNotIn("amModelBars", self.src)

    def test_account_toolbar_is_compact(self):
        # 账号少时搜索/分组/标签下拉价值低，工具栏只保留高频操作和“更多”。
        self.assertNotIn('id="acctSearch"', self.src)
        self.assertNotIn("全部分组", self.src)
        self.assertNotIn("全部标签", self.src)
        self.assertNotIn("搜索邮箱", self.src)
        self.assert_contains('class="tb-more"')
        self.assert_contains("导出账号…")
        self.assert_contains("检测资格")

    def test_switch_action_has_visible_label(self):
        self.assert_contains('class="icobtn switchbtn"')
        self.assert_contains(">切换</button>")

    def test_settings_toggles_are_accessible(self):
        self.assert_contains('<button type="button" class="toggle')
        self.assert_contains('role="switch" aria-checked="')
        self.assert_contains("el.setAttribute('aria-checked'")

    def test_auto_switch_quota_dependency_is_visible(self):
        self.assert_contains("quotaInert")
        self.assert_contains("未生效：需先开启")
        self.assert_contains(
            "if (key === 'auto_switch' || key === 'auto_switch_quota') renderSettings()")

    def test_success_rate_is_not_hardcoded(self):
        self.assertNotIn("success_rate: 100.0", self.src)
        self.assertNotIn("m.success_rate === undefined ? 100", self.src)
        self.assert_contains("success_rate_scope")
        self.assert_contains("success_rate_note")
        self.assertNotIn('"files_parsed": 0', self.src)

    def test_selected_export_requires_confirmation(self):
        start = self.src.index("async function batchExportAccts()")
        end = self.src.index("function removeAccount", start)
        self.assertTrue("confirm('导出所选账号" in self.src[start:end])

    def test_full_state_restore_ui_is_wired(self):
        self.assert_contains("tabBtn('full', '完整恢复')")
        self.assert_contains("async function previewFullImport")
        self.assert_contains("async function importFullApply")
        self.assert_contains("body.get(\"kind\") == \"full\"")

    def test_smart_switch_policy_ui_is_wired(self):
        self.assert_contains("async function saveSetting")
        self.assert_contains("auto_switch_strategy")
        self.assert_contains("auto_switch_idle_only")
        self.assert_contains("auto_switch_reserve")

    def test_quota_value_and_model_performance_ui_are_wired(self):
        self.assert_contains("function quotaValueLine")
        self.assert_contains("weekly_value_cny")
        self.assert_contains("模型性能")
        self.assert_contains("p50_tps")

    def test_profile_manager_ui_and_api_are_wired(self):
        self.assert_contains("id=\"profilesPanel\"")
        self.assert_contains("async function loadProfilesPanel")
        self.assert_contains("async function profileAction")
        self.assert_contains("/api/profiles/start")
        self.assert_contains("def profile_start")

    def test_language_switch_ui_is_wired(self):
        self.assert_contains("let UI_LANG = 'zh'")
        self.assert_contains("async function setLanguage")
        self.assert_contains("syncLanguageFromState")
        self.assert_contains("row('语言'")

    def test_usage_metric_cards_render_for_all_ranges(self):
        self.assert_contains("usageStat('terminal', 'amber'")
        self.assert_contains("usageStat('activity', 'blue'")
        self.assert_contains("usageStat('gauge', 'cyan'")
        self.assert_contains("usageStat('sparkles'")
        self.assert_contains("todayOnly ? '今日 $'")
        self.assert_contains("am-stat-row cols-4")

    def test_long_range_usage_switches_to_monthly_and_heatmap(self):
        self.assert_contains("const monthlyChart = !hoursMode && labels.length > 30")
        self.assert_contains("const key = k.slice(0, 7)")
        self.assert_contains("if (!hoursMode && labels.length > 30)")
        self.assert_contains("monthlyChart ? '按月 token'")
        self.assert_contains("labels.length <= 98 ? '13 周活跃点阵'")
        self.assert_contains("const chartClass = monthlyChart ? 'chart-scroll monthly-chart' : 'chart-scroll';")
        self.assertNotIn("const chartWidth =", self.src)
        self.assert_contains("style=\"--weeks:' + weeks")

    def test_usage_hour_distribution_uses_bar_chart(self):
        # 24 小时分布用柱高表示用量，不再用颜色深浅。
        self.assert_contains('class="hourbars"')
        self.assert_contains("const HOUR_LABELS = [0, 6, 12, 18, 23]")
        self.assertNotIn('class="heat"', self.src)
        self.assert_contains("const tickEvery = Math.max(1, Math.ceil(chartRows.length / 12));")

    def test_usage_model_throughput_fits_without_scrollbar(self):
        self.assert_contains(".tokbars{display:flex;align-items:flex-end;gap:clamp(2px,.35vw,5px);height:124px;padding:6px 8px 0;width:100%;min-width:0}")
        self.assert_contains(".tokbars .col b{font-size:10px;color:var(--muted);font-weight:400;white-space:nowrap}")
        self.assert_contains(".legend-row{display:flex;flex-wrap:wrap;gap:6px 12px;")

    def test_english_i18n_keys_for_accounts_and_usage(self):
        self.assert_contains("<span>Antigravity 账号切换</span>")
        self.assert_contains("'agy 不可用': 'agy unavailable'")
        self.assert_contains("'近 7 天': '7d'")

    def test_wide_tables_and_usage_stats_are_responsive(self):
        self.assert_contains(".table-wrap{width:100%;overflow-x:auto")
        self.assert_contains(".am-stat-row.cols-5")
        self.assert_contains('class="am-stat-row cols-')

    def test_mini_switcher_and_account_sort_pagination_contracts(self):
        self.assert_contains('id="page-mini"')
        self.assert_contains('id="miniBtn"')
        self.assert_contains("function renderMini")
        self.assert_contains("function setAccountSort")
        self.assert_contains("const ACCOUNT_PAGE_SIZE = 12")
        self.assert_contains("agy_accounts_sort")
        self.assert_contains('class="listfoot-pager"')
        self.assertNotIn('id="acctSearch"', self.src)


class HeadersTest(unittest.TestCase):
    def test_csp_and_permissions_policy_present(self):
        headers = agy.security_headers()
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIn("camera=()", headers["Permissions-Policy"])

    def test_quota_trigger_setting_default_on(self):
        self.assertTrue(agy.DEFAULT_SETTINGS["auto_switch_quota"])
        store = _make_store()
        self.assertTrue(agy.load_settings(store)["auto_switch_quota"])
        store["settings"] = {"auto_switch_quota": False}
        self.assertFalse(agy.load_settings(store)["auto_switch_quota"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
