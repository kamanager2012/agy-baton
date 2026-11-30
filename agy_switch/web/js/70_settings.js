/* ============================== 设置 ============================== */
let SETTINGS_TAB = (window.__settingsTab === 'account' || window.__settingsTab === 'advanced' ||
  window.__settingsTab === 'about') ? window.__settingsTab : 'general';
function setSettingsTab(t) { SETTINGS_TAB = t; renderSettings(); }
function renderSettings() {
  const st = STATE.data;
  if (!st) return;
  const cfg = st.settings || {};
  // 额度阈值触发是「额度耗尽自动切号」的附加条件：总开关关闭时该开关不生效。
  const quotaInert = !!cfg.auto_switch_quota && !cfg.auto_switch;
  const live = st.live || {};
  const daemon = st.daemon || {};
  const row = (title, desc, ctrl) =>
    '<div class="set-row"><div class="set-txt"><div class="t">' + title + '</div>' +
    (desc ? '<div class="d">' + desc + '</div>' : '') + '</div><div class="set-ctrl">' + ctrl + '</div></div>';
  const toggle = (key, label) => '<button type="button" class="toggle' + (cfg[key] ? ' on' : '') +
    '" role="switch" aria-checked="' + (cfg[key] ? 'true' : 'false') + '" aria-label="' + esc(label) +
    '" data-key="' + key + '" onclick="toggleSetting(this)"></button>';
  const tabs = [['general', '通用'], ['account', '账号'], ['advanced', '高级'], ['about', '关于']]
    .map(p => '<button class="seg-btn' + (SETTINGS_TAB === p[0] ? ' on' : '') +
      '" onclick="setSettingsTab(\'' + p[0] + '\')">' + p[1] + '</button>').join('');

  let body = '';
  if (SETTINGS_TAB === 'general') {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('gauge') + '<span>运行环境</span>' +
        '<span class="sub-inline">只读</span></div>' +
        row('语言', '界面与 CLI 默认语言', '<select onchange="setLanguage(this.value)"><option value="zh"' + (cfg.language !== 'en' ? ' selected' : '') + '>中文</option><option value="en"' + (cfg.language === 'en' ? ' selected' : '') + '>English</option></select>') +
        row('agy 版本', 'Antigravity CLI 主程序版本', '<b class="mono">' + esc(st.agy_version) + '</b>') +
        row('agy-switch 版本', '本工具（精简版）版本', '<b class="mono">v' + esc(st.lite_version) + '</b>') +
        row('凭据存储', 'agy 的登录凭据所在位置', '<span>' + trText('文件') + (UI_LANG === 'en' ? ' (' : '（') + esc(st.storage || trText('WSL 检测')) + (UI_LANG === 'en' ? ')' : '）') + '</span>') +
        row('当前登录', 'agy 正在使用的账号', '<span>' + esc(live.email || '未登录') + '<span class="muted"> · ' + esc(live.expires_text || '') + '</span></span>') +
        row('access token', '当前凭据的令牌指纹', '<span class="mono">' + esc(live.token_hint || '—') + '</span>') +
        row('运行中会话', '进程内缓存旧凭据，切换后需重启', UI_LANG === 'en' ? '<b>' + (st.running_count || 0) + '</b>' : '<b>' + (st.running_count || 0) + '</b> 个') +
        row('调用日志', '解析自 agy 运行日志', UI_LANG === 'en' ? (st.calls ? st.calls.files : 0) + ' files · Last ' + esc((st.calls || {}).last_text || 'None') : (st.calls ? st.calls.files : 0) + ' 份 · 最近 ' + esc((st.calls || {}).last_text || '无')) +
      '</div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('terminal') + '<span>维护操作</span></div>' +
        row('刷新全部额度', '重新向 Google 拉取 5h / 周配额', '<button class="am-btn-ghost" onclick="refreshQuota(this)">立即刷新</button>') +
        row('系统通知', '系统通知（Windows Toast / macOS 通知中心 / Linux notify-send）', toggle('notify', '系统通知')) +
        row('重启 agy 会话', '原地重启：herdr/tmux 在同一个 pane 里续接；裸终端才开新窗口', '<button class="am-btn-ghost warn" onclick="openRestartPicker(this)">重启 (' + (st.running_count || 0) + ')</button>') +
        row('清空额度快照', '删除本地 quota_history.jsonl（用量趋势重置）', '<button class="am-btn-ghost danger" onclick="clearHistory(this)">清空</button>') +
        row('重新扫描日志', '清空解析缓存，重新统计请求日志', '<button class="am-btn-ghost" onclick="reloadAll(this)">重新扫描</button>') +
      '</div>';
  } else if (SETTINGS_TAB === 'account') {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('users') + '<span>账号设置</span>' +
        '<span class="sub-inline">修改立即生效，无需保存</span></div>' +
        row('同步写入系统钥匙串', '与 Antigravity-Manager 行为一致（macOS Keychain / Linux 钥匙串；WSL 下 agy 读文件）', toggle('keyring', '同步写入系统钥匙串')) +
        row('同时写 IDE / 语言服务兼容凭据', 'jetski-standalone / oauth_creds.json / google_accounts.json', toggle('full_sync', '同时写 IDE / 语言服务兼容凭据')) +
        row('切换后自动结束旧 agy 会话', '让新账号立刻生效（会中断正在跑的会话）', toggle('restart_after_switch', '切换后自动结束旧 agy 会话')) +
        row('额度耗尽自动切号', '盯 agy 日志：429 时自动切到余量最多的号（只重启 tmux/herdr 会话）', toggle('auto_switch', '额度耗尽自动切号')) +
        row('额度阈值触发', '日志没等到 429 时，5H 额度低于阈值也自动切（与日志触发共用策略）' +
            (quotaInert ? '<span class="dep">' + L('未生效：需先开启「额度耗尽自动切号」', 'Inactive: enable “Auto-switch when quota depletes” first') + '</span>' : ''),
            toggle('auto_switch_quota', '额度阈值触发') +
            (quotaInert ? '<span class="badge">' + L('未生效', 'Inactive') + '</span>' : '')) +
        row('触发阈值', '5H 剩余低于此比例时触发；0% 表示完全耗尽', '<input type="number" min="0" max="50" step="1" value="' + Math.round((cfg.auto_switch_threshold || 0) * 100) + '" onchange="saveSetting(\'auto_switch_threshold\', Number(this.value)/100, this)">') +
        row('选号策略', '最佳余量 / 账号优先级 / 按优先级轮换候选', '<select onchange="saveSetting(\'auto_switch_strategy\', this.value, this)">' +
          [['best', '最佳余量'], ['priority', '优先级优先'], ['round_robin', '优先级轮换']].map(p => '<option value="' + p[0] + '"' + (cfg.auto_switch_strategy === p[0] ? ' selected' : '') + '>' + p[1] + '</option>').join('') + '</select>') +
        row('冷却时间', '两次自动切换的最小间隔（秒）', '<input type="number" min="30" max="7200" step="30" value="' + (cfg.auto_switch_cooldown || 600) + '" onchange="saveSetting(\'auto_switch_cooldown\', Number(this.value), this)">') +
        row('连续切换上限', '仍无额度时停止自动切换（次）', '<input type="number" min="1" max="20" step="1" value="' + (cfg.auto_switch_max_hops || 3) + '" onchange="saveSetting(\'auto_switch_max_hops\', Number(this.value), this)">') +
        row('周额度保留', '候选账号周额度低于此比例时不切（%）', '<input type="number" min="0" max="50" step="1" value="' + Math.round((cfg.auto_switch_reserve || 0) * 100) + '" onchange="saveSetting(\'auto_switch_reserve\', Number(this.value)/100, this)">') +
        row('仅空闲时切换', 'agy 近期仍有日志输出时等待，避免中断当前回合', toggle('auto_switch_idle_only', '仅空闲时切换')) +
        row('空闲判定窗口', '最近多少秒没有 agy 日志输出才算空闲（秒）', '<input type="number" min="10" max="1800" step="10" value="' + (cfg.auto_switch_idle_seconds || 120) + '" onchange="saveSetting(\'auto_switch_idle_seconds\', Number(this.value), this)">') +
      '</div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('swap') + '<span>账号库</span></div>' +
        row('账号数量', '已收进本地账号库的账号', UI_LANG === 'en' ? '<b>' + ((st.accounts || []).length) + '</b>' : '<b>' + ((st.accounts || []).length) + '</b> 个') +
        row('当前活跃账号', '切换/登录时记录的活跃账号', '<span>' + esc((st.active && (st.accounts || []).find(a => a.id === st.active) || {}).email || live.email || '—') + '</span>') +
        row('导出账号库', '导出 JSON（可选是否含登录凭据）', '<button class="am-btn-ghost" onclick="exportAccounts()">导出</button>') +
      '</div>';
  } else if (SETTINGS_TAB === 'advanced') {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('terminal') + '<span>后台服务与对话</span>' +
        '<span class="sub-inline">agy 的账号缓存 / 重启边界</span></div>' +
        row('remote-control 守护进程', 'systemd <span class="mono">' + esc(daemon.unit_state || 'inactive') + '</span> · 检查于 ' + esc(daemon.checked_text || '—'),
            (daemon.active ? '<b style="color:var(--amber)">运行中</b>' : '<span class="muted">未运行</span>')) +
        row('当前 agy 会话', '每个会话在进程内缓存旧账号', UI_LANG === 'en' ? String(st.running_count || 0) : (st.running_count || 0) + ' 个') +
        row('重启 agy 后台守护进程', 'stop + start remote-control daemon，让它重新读取当前凭据', '<button class="am-btn-ghost warn" onclick="restartDaemon(this)"' +
            (daemon.active ? '' : ' disabled title="守护进程未运行"') + '>' + (daemon.active ? '重启守护进程' : '未运行') + '</button>') +
        row('一条命令切换并续接', '切号 → 当前终端直接续接最近对话（不再结束任何会话）', '<button class="am-btn-ghost" onclick="copyCmd(\'agy-switch use &lt;序号|邮箱&gt;\')">复制命令</button>') +
        row('tmux 模式', '把 agy 跑进 tmux 后，切号 + --restart 在同一窗口重启并续接', '<button class="am-btn-ghost" onclick="copyCmd(\'agy-switch tmux\')">复制命令</button>') +
        row('列出本地对话', '查看 conversation_summaries.db 里的历史会话与完整 ID', '<button class="am-btn-ghost" onclick="showConversations()">查看对话</button>') +
      '</div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('users') + '<span>并行实例</span>' +
        '<span class="sub-inline">独立登录与历史，共享 MCP / Skills</span></div><div id="profilesPanel" class="empty">正在加载并行实例…</div></div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('info') + '<span>常用命令</span></div>' +
        '<div class="code mono" style="padding:12px 14px">agy-switch status<br>agy-switch conversations<br>agy-switch switch &lt;' + trText('序号|邮箱') + '&gt; --restart -c<br>agy-switch ls --no-quota<br>agy-switch serve --open</div>' +
      '</div>';
  } else {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('info') + '<span>关于 agy-switch</span></div>' +
        '<div class="notice" style="margin-top:0">只保留切号与用量相关能力：<b>仪表盘 / 账号 / 请求日志 / 用量统计 / 设置</b>；' +
        '反代（proxy）、中转站（apikey.fun）、User Tokens、安全风控等模块全部不移植。</div>' +
        '<div class="notice">视觉与信息结构参考 Antigravity-Manager（CC BY-NC-SA 4.0）；本工具以 CC BY-NC-SA 4.0 发布，非商业使用。' +
        '请求日志/用量统计改用本机 agy 日志、会话库与额度快照 —— agy 本地不记录 token 计数，所以统计维度是「逐条调用审计 + token 账本 + 额度消耗」。</div>' +
        row('agy 版本', '', '<span class="mono">' + esc(st.agy_version) + '</span>') +
        row('agy-switch 版本', '精简版', '<span class="mono">v' + esc(st.lite_version) + '</span>') +
        row('检查更新', 'GitHub Releases 最新版本（不自动升级）',
            '<button class="am-btn-ghost" onclick="checkUpdate(this)">检查</button>' +
            '<span id="updStatus" class="upd-status"></span>') +
        row('项目地址', 'GitHub（公开仓库）', '<a class="am-btn-ghost" href="https://github.com/kamanager2012/agy-switch" target="_blank" rel="noopener">打开</a>') +
        row('许可协议', 'CC BY-NC-SA 4.0（非 OSI 开源许可）', '<span>非商业 · 署名 · 相同方式共享</span>') +
      '</div>';
  }

  $('#page-settings').innerHTML =
    '<div class="am-dash-head">' +
      '<div><h1 class="am-page-title">设置</h1>' +
      '<div class="am-page-sub">修改即时保存 · 只有「关于」与版本信息是只读的</div></div>' +
      '<div class="am-head-actions"><span class="seg">' + tabs + '</span></div>' +
    '</div>' + body;
  if (SETTINGS_TAB === 'advanced') loadProfilesPanel();
}
async function loadProfilesPanel() {
  const panel = $('#profilesPanel');
  if (!panel) return;
  try {
    const r = await api('/api/profiles');
    const rows = r.profiles || [];
    panel.innerHTML = rows.length ? rows.map(p => {
      const running = p.status === 'running';
      return '<div class="set-row"><div class="set-txt"><div class="t">' + esc(p.label) +
        ' <span class="tag ' + (running ? 'ok' : '') + '">' + (running ? '运行中' : '已停止') + '</span></div>' +
        '<div class="d">' + esc(p.config_mode === 'cloned' ? '独立配置' : '共享配置') +
        (p.pid ? ' · PID ' + p.pid : '') + '</div></div><div class="set-ctrl">' +
        '<button class="am-btn-ghost" data-account="' + esc(p.account_id || p.profile_id) + '" data-action="' + (running ? 'stop' : 'start') + '" onclick="profileAction(this)">' + (running ? '停止' : '启动') + '</button>' +
        (!running ? '<button class="am-btn-ghost" data-account="' + esc(p.account_id || p.profile_id) + '" data-action="clone" onclick="profileAction(this)">克隆配置</button>' : '') +
        '</div></div>';
    }).join('') : '<div class="empty">还没有并行实例；可先用 CLI「agy-switch run &lt;账号&gt;」创建。</div>';
  } catch (e) {
    panel.innerHTML = '<div class="empty">加载失败：' + esc(e.message) + '</div>';
  }
}
async function profileAction(btn) {
  const account = btn.dataset.account;
  const action = btn.dataset.action;
  const endpoint = action === 'start' ? '/api/profiles/start' : action === 'stop' ? '/api/profiles/stop' : '/api/profiles/config/clone';
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = '处理中…';
  try {
    await postJSON(endpoint, { account });
    toast('实例操作完成');
    await loadProfilesPanel();
  } catch (e) { toast('实例操作失败：' + e.message, true); }
  btn.disabled = false;
  btn.textContent = old;
}
async function saveSetting(key, value, btn) {
  const old = btn ? btn.value : '';
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/settings', { [key]: value });
    STATE.data.settings = r.settings;
    toast('已保存设置');
  } catch (e) {
    if (btn) btn.value = old;
    toast('保存失败：' + e.message, true);
  }
  if (btn) btn.disabled = false;
}
async function toggleSetting(el) {
  const key = el.dataset.key;
  const value = !el.classList.contains('on');
  el.classList.toggle('on', value);
  el.setAttribute('aria-checked', value ? 'true' : 'false');
  try {
    const r = await postJSON('/api/settings', { [key]: value });
    STATE.data.settings = r.settings;
    if (key === 'auto_switch' || key === 'auto_switch_quota') renderSettings();
    toast('已保存设置');
  } catch (e) {
    el.classList.toggle('on', !value);
    el.setAttribute('aria-checked', value ? 'false' : 'true');
    toast('保存失败：' + e.message, true);
  }
}
async function clearHistory(btn) {
  if (!confirm('清空本地额度快照？（不影响账号，只是用量趋势重置）')) return;
  try {
    const r = await postJSON('/api/quota/history/clear', {});
    toast('已清空 ' + Math.round((r.removed_bytes || 0) / 1024) + ' KB 快照');
    await refreshState();
  } catch (e) { toast('清空失败：' + e.message, true); }
}
async function reloadAll(btn) {
  btn.disabled = true;
  try { await refreshState(true); toast('已重新扫描'); }
  finally { btn.disabled = false; }
}

