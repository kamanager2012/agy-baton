/* ============================== 全局动作 ============================== */
async function refreshState(force, opts) {
  opts = opts || {};
  STATE.data = await api('/api/state' + (force ? '?force=1' : ''));
  syncLanguageFromState();
  // 后端升级后自动重载，避免窗口停在上一个版本的界面上
  const sv = STATE.data && STATE.data.app_version;
  if (sv && APP_VERSION && sv !== APP_VERSION) {
    location.reload(true);
    return;
  }
  renderShell();
  if (!opts.keepPage) await loadPage(ROUTE);
  // 额度在后台刷新：先显示缓存，4 秒后再取一次，最多重试 15 次（约 1 分钟）
  if (STATE.data && STATE.data.quota_pending) {
    window.__quotaRetry = (window.__quotaRetry || 0) + 1;
    if (window.__quotaRetry <= 15 && !window.__quotaTimer) {
      window.__quotaTimer = setTimeout(() => {
        window.__quotaTimer = null;
        refreshState(false, { keepPage: opts.keepPage }).catch(() => {});
      }, 4000);
    }
  } else {
    window.__quotaRetry = 0;
  }
}
function markUpdateBadge(latest) {
  const link = document.querySelector('a[data-page="settings"]');
  if (!link || link.querySelector('.tab-dot')) return;
  link.insertAdjacentHTML('beforeend',
    '<span class="tab-dot" title="' + esc(L('有新版本 v' + latest, 'New version v' + latest)) + '"></span>');
}
function updStatusHtml(r) {
  if (!r) return '';
  if (!r.latest) {
    return esc(L('检查失败：', 'Check failed: ')) + esc(r.error || '—');
  }
  const rel = String(r.url || '');
  const link = rel.indexOf('https://github.com/') === 0
    ? ' <a href="' + esc(rel) + '" target="_blank" rel="noopener">' + esc(L('打开 Release', 'Open release')) + '</a>' : '';
  const cmd = ' <button class="am-btn-ghost" style="padding:3px 9px;font-size:11.5px" onclick="copyCmd(' +
    jsArg(r.upgrade_hint || 'git pull && ./install.sh --upgrade') + ')">' + esc(L('复制升级命令', 'Copy upgrade command')) + '</button>';
  if (r.has_update) {
    return '<b style="color:var(--amber)">' + esc(L('发现新版本 v' + r.latest, 'New version v' + r.latest)) + '</b>' +
      ' · ' + esc(L('当前 v' + r.current, 'current v' + r.current)) + link + cmd;
  }
  const when = r.checked_at ? new Date(r.checked_at * 1000).toLocaleTimeString('zh-CN', { hour12: false }) : '';
  return esc(L('已是最新 v' + r.current, 'Up to date (v' + r.current + ')')) +
    (when ? ' · ' + esc(L('检查于 ', 'checked at ') + when) : '') + link;
}
async function checkUpdate(btn) {
  const old = btn ? btn.textContent : '';
  const st0 = $('#updStatus');
  if (btn) { btn.disabled = true; btn.textContent = L('检查中…', 'Checking…'); }
  if (st0) st0.textContent = '';
  try {
    const r = await api('/api/update/check?force=1');
    const st = $('#updStatus');
    if (st) st.innerHTML = updStatusHtml(r);
    if (!r.latest) {
      toast(L('检查失败：', 'Check failed: ') + (r.error || L('拿不到远端版本', 'no remote version')), true);
    } else if (r.has_update) {
      toast(L('发现新版本 v' + r.latest + '（当前 v' + r.current + '）', 'New version v' + r.latest + ' (current v' + r.current + ')'));
      markUpdateBadge(r.latest);
    } else {
      toast(L('已是最新版本 v' + r.current, 'Already up to date (v' + r.current + ')'));
    }
    try {
      localStorage.setItem('agy_update_check', JSON.stringify({
        ts: Date.now(), latest: r.latest, has_update: r.has_update, url: r.url,
      }));
    } catch (e) {}
  } catch (e) {
    toast(L('检查失败：', 'Check failed: ') + e.message, true);
  }
  if (btn) { btn.disabled = false; btn.textContent = old; }
}
async function autoCheckUpdate() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem('agy_update_check') || 'null'); } catch (e) {}
  if (saved && saved.has_update && saved.latest) markUpdateBadge(saved.latest);
  const stale = !saved || !saved.ts || (Date.now() - saved.ts > 24 * 3600 * 1000);
  if (!stale) return;
  try {
    const r = await api('/api/update/check');
    try {
      localStorage.setItem('agy_update_check', JSON.stringify({
        ts: Date.now(), latest: r.latest, has_update: r.has_update, url: r.url,
      }));
    } catch (e) {}
    if (r.has_update) {
      markUpdateBadge(r.latest);
      toast(L('发现新版本 v' + r.latest + '，可在「设置 → 关于」查看',
              'New version v' + r.latest + ' — see Settings → About'));
    }
  } catch (e) { /* 静默：更新检查失败不打扰正常使用 */ }
}

async function refreshQuota(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/quota/refresh', {});
    toast('已刷新 ' + r.count + ' 个账号额度');
    await refreshState();
  } catch (e) { toast('刷新失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
async function checkSwitchHealth(email, startedAt) {
  // 后端切完会用新凭据跑一次 `agy models`；这里轮询结果，失败才提示
  for (let i = 0; i < 15; i++) {
    await new Promise(r => setTimeout(r, 2000));
    let h;
    try { h = await api('/api/health'); } catch (e) { return; }
    const c = h.switch_check || {};
    if (!c.ts || c.ts < (startedAt - 2)) continue;
    if (email && c.email && c.email !== email) continue;
    if (c.ok === false) toast('切换后自检失败：agy 没跑通（' + (c.detail || '未知原因') + '）', true);
    return;
  }
}
async function switchTo(id, btn, resume, restart) {
  if (restart && !confirm('会结束正在跑的 agy 会话：当前回合中断，随后在新账号下续接同一段对话。继续？')) return;
  if (btn) btn.disabled = true;
  const startedAt = Date.now() / 1000;
  try {
    const r = await postJSON('/api/switch', { id: id, resume: !!resume, restart: !!restart });
    const rr = r.restarted || {};
    let msg = '已切换到 ' + (r.email || id);
    if (rr.respawned && rr.respawned.length) msg += '（已原地重启 ' + rr.respawned.length + ' 个会话并续接）';
    else if (r.running) msg += '（' + r.running + ' 个旧会话会写回旧凭据、可能撤销这次切换）';
    if (r.resume && r.resume.ok) msg += '，已在新终端续接' + (r.resume.title ? '「' + r.resume.title + '」' : '最近对话');
    else if (resume && r.resume && !r.resume.ok) msg += '；自动续接失败：' + (r.resume.error || '未知原因') + '，可手动运行 ' + (r.resume.fallback || 'agy -c');
    toast(msg);
    if (r.warning) toast(r.warning, true);
    await refreshState();
    checkSwitchHealth(r.email, startedAt);
  } catch (e) {
    toast('切换失败：' + e.message, true);
    if (btn) btn.disabled = false;
  }
}
async function checkEligibility(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/eligibility/check', {});
    let msg = '已检测 ' + (r.checked || 0) + ' 个账号';
    const blocked = r.blocked || [];
    if (blocked.length) msg += '；agy 不可用：' + blocked.map(b => b.email).join('、');
    else msg += '，全部 agy 可调度';
    if ((r.failed || []).length) msg += '；失败 ' + r.failed.length + ' 个：' + r.failed.join('、');
    toast(msg, blocked.length > 0);
    await refreshState();
  } catch (e) { toast('检测资格失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
let RP_STATE = null;

async function restartAgy(btn) { return openRestartPicker(btn); }

async function openRestartPicker(btn) {
  if (btn) btn.disabled = true;
  try {
    RP_STATE = await api('/api/agy/sessions?limit=80');
  } catch (e) {
    toast(L('读取会话失败：', 'Failed to load sessions: ') + e.message, true);
    if (btn) btn.disabled = false;
    return;
  }
  if (btn) btn.disabled = false;
  rpRender('');
}

function rpKindLabel(kind) {
  if (kind === 'herdr') return 'herdr';
  if (kind === 'tmux') return 'tmux';
  return L('裸终端', 'terminal');
}
function rpShortCwd(cwd) {
  if (!cwd) return L('未知目录', 'unknown dir');
  const parts = String(cwd).split('/').filter(Boolean);
  return parts.length ? parts.slice(-2).join('/') : String(cwd);
}
function rpConvRows(filter) {
  const list = (RP_STATE && RP_STATE.conversations) || [];
  const q = String(filter || '').trim().toLowerCase();
  const rows = list.filter(c => !q || String(c.title || '').toLowerCase().includes(q) ||
                                String(c.id || '').toLowerCase().includes(q))
    .map(c =>
      '<div class="rp-crow"><button onclick="rpResume(' + jsArg(c.id) + ', this)">' +
      '<span class="t" data-no-i18n>' + esc(c.title || (UI_LANG === 'en' ? '(Untitled)' : '(无标题)')) + '</span>' +
      '<span class="d"><span class="mono">' + esc(c.short || '') + '</span> · ' +
      esc(c.modified_text || '') + ' · ' + (c.steps || 0) + ' steps</span></button></div>').join('');
  return rows || '<div class="rp-empty">' + L('没有匹配的历史会话', 'No matching conversations') + '</div>';
}
function rpRender(filter) {
  const d = RP_STATE || { running: [], conversations: [] };
  const running = d.running || [];
  const runRows = running.map(s => {
    const conv = s.conversation
      ? ((s.title ? '<span data-no-i18n>' + esc(s.title) + '</span> ' : '') +
         '<span class="mono">' + esc(String(s.conversation).slice(0, 8)) + '</span>')
      : L('按目录自动匹配', 'auto-match by directory');
    return '<label class="rp-row"><input type="checkbox" class="rp-chk" checked ' +
      'data-kind="' + esc(s.kind) + '" data-pane="' + esc(s.pane) + '" data-pid="' + s.pid + '" ' +
      'onchange="rpUpdateCount()">' +
      '<span class="rp-kind ' + esc(s.kind) + '">' + rpKindLabel(s.kind) + '</span>' +
      '<span class="rp-main"><b>' + esc(rpShortCwd(s.cwd)) + '</b><span>' + conv + '</span></span>' +
      '<span class="rp-pid">pid ' + s.pid + (s.restartable ? '' : ' · ' + L('新窗口', 'new window')) + '</span>' +
      '</label>';
  }).join('');
  const runBlock = running.length ? runRows :
    '<div class="rp-empty">' + L('没有检测到运行中的 agy 会话；点「全部重启」会新开一个窗口续接。',
                                 'No running agy session. "Restart all" opens a new window to continue.') + '</div>';
  const html =
    '<div class="overlay" onclick="if(event.target===this)closeModal()">' +
    '<div class="modal rp" role="dialog" aria-modal="true"><button class="close" onclick="closeModal()">✕</button>' +
    '<h3>' + L('重启 agy 会话', 'Restart agy sessions') + '</h3>' +
    '<div class="notice" style="margin-top:0">' +
      L('切换账号后，正在运行的 agy 仍缓存旧凭据；重启会用新账号继续原来的对话。未完成的回合会中断，历史保留。',
        'Running agy processes keep the old credentials after switching; restarting resumes each conversation under the new account. In-flight turns are interrupted, history is kept.') +
    '</div>' +
    '<div class="rp-sec"><div class="rp-h"><span>' + L('正在运行', 'Running') + '</span>' +
      '<span class="n">' + running.length + '</span><span class="grow"></span>' +
      '<span class="n">' + L('取消勾选可跳过某个窗口', 'uncheck to skip a window') + '</span></div>' +
      '<div class="rp-list" id="rpList">' + runBlock + '</div></div>' +
    '<div class="rp-sec"><div class="rp-h"><span>' + L('续接历史会话', 'Resume a saved conversation') + '</span>' +
      '<span class="grow"></span><span class="n">' + L('点一条 → 新窗口打开（使用当前账号）', 'click one → opens in a new window with the current account') + '</span></div>' +
      '<input class="rp-search" id="rpSearch" placeholder="' + L('搜索标题或会话 ID…', 'Search title or conversation ID…') + '" ' +
        'oninput="rpFilterConvs(this.value)">' +
      '<div class="rp-convs" id="rpConvs">' + rpConvRows(filter) + '</div></div>' +
    '<div class="rp-foot">' +
      '<button class="am-btn-ghost" onclick="closeModal()">' + L('取消', 'Cancel') + '</button>' +
      '<button class="am-btn-ghost warn" id="rpSelBtn" onclick="rpRestartSelected(this)">' +
        L('只重启选中', 'Restart selected') + ' (' + running.length + ')</button>' +
      '<button class="am-btn-primary" onclick="rpRestartAll(this)">' +
        L('全部重启', 'Restart all') + ' (' + running.length + ')</button>' +
    '</div></div></div>';
  $('#modal-root').innerHTML = html;
  rpUpdateCount();
}
function rpFilterConvs(value) {
  const box = $('#rpConvs');
  if (box) box.innerHTML = rpConvRows(value);
}
function rpTargets() {
  return Array.from(document.querySelectorAll('.rp-chk:checked')).map(el => ({
    kind: el.dataset.kind, pane: el.dataset.pane || '', pid: Number(el.dataset.pid || 0),
  }));
}
function rpUpdateCount() {
  const btn = $('#rpSelBtn');
  if (!btn) return;
  const n = rpTargets().length;
  btn.textContent = L('只重启选中', 'Restart selected') + ' (' + n + ')';
  btn.disabled = n === 0;
}
async function rpRestartSelected(btn) {
  const targets = rpTargets();
  if (!targets.length) return;
  await rpDoRestart(btn, targets);
}
async function rpRestartAll(btn) { await rpDoRestart(btn, null); }
async function rpDoRestart(btn, targets) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/agy/restart', targets ? { targets: targets } : {});
    const term = r.terminal || {};
    const parts = [];
    if ((r.respawned || []).length) parts.push(L('原地重启 ' + r.respawned.length + ' 个会话（herdr / tmux 原窗口）',
                                                  r.respawned.length + ' session(s) restarted in place'));
    if (r.count) parts.push(L('结束 ' + r.count + ' 个旧会话', r.count + ' old session(s) stopped'));
    if ((r.failed || []).length) parts.push(L('原地重启失败 ' + r.failed.length + ' 个（未开新窗口，可重试）',
                                                r.failed.length + ' in-place restart(s) failed (no new window was opened)'));
    if (term.ok) parts.push(L('已在新窗口打开 agy ' + (term.command || 'agy -c') + ' 续接',
                              'opened a new window: ' + (term.command || 'agy -c')));
    else if (term.fallback) { copyCmd(term.fallback); parts.push(L('新窗口打开失败，已复制命令：' + term.fallback,
                                                                  'could not open a window; command copied: ' + term.fallback)); }
    else if (!targets && !r.count && !(r.respawned || []).length && !(r.failed || []).length) parts.push(L('没有运行中的会话', 'no running sessions'));
    toast(parts.join(L('，', ', ')) || L('完成', 'done'), (r.failed || []).length > 0);
    closeModal();
    await refreshState();
  } catch (e) { toast(L('重启失败：', 'Restart failed: ') + e.message, true); }
  if (btn) btn.disabled = false;
}
async function rpResume(conv, btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/terminal/open', { conversation: conv });
    if (r.ok) {
      toast(L('已在新窗口打开并续接该会话', 'Opened the conversation in a new window'));
      closeModal();
    } else if (r.fallback) {
      copyCmd(r.fallback);
      toast(L('新窗口打开失败，已复制命令：', 'Could not open a window; command copied: ') + r.fallback, true);
    } else {
      toast(L('打开失败：', 'Open failed: ') + (r.error || 'unknown error'), true);
    }
  } catch (e) { toast(L('打开失败：', 'Open failed: ') + e.message, true); }
  if (btn) btn.disabled = false;
}
let addTab = 'oauth';
async function addAccount(tab) {
  addTab = tab || addTab || 'oauth';
  let src = { live_email: '', ccswitch: [], am: { accounts: [] } };
  try { src = await api('/api/import/sources'); } catch (e) {}
  const tabBtn = (key, text) => '<button class="' + (addTab === key ? 'on' : '') +
    '" onclick="addAccount(\'' + key + '\')">' + text + '</button>';
  let pane = '';
  if (addTab === 'oauth') {
    pane = '<p class="muted" style="font-size:12.5px;margin:2px 0 12px">用 Google 登录一个新账号，授权后自动导入。</p>' +
      '<button class="primary" onclick="startAddFlow()">开始 Google 登录</button>';
  } else if (addTab === 'live') {
    pane = src.live_email
      ? '<div class="imp-row"><div><b>' + esc(src.live_email) + '</b>' +
        '<div class="muted" style="font-size:11.5px">agy 当前登录凭据</div></div>' +
        '<button class="primary" onclick="importApply(\'live\', this)">导入</button></div>'
      : '<div class="empty">没有检测到 agy 当前登录（先在 agy 里登录）</div>';
  } else if (addTab === 'am') {
    const amDir = (src.am && src.am.dir) || '';
    const amList = (src.am && src.am.accounts) || [];
    pane = amList.length
      ? '<p class="muted" style="font-size:12.5px;margin:2px 0 10px">读取自 <span class="mono">' +
          esc(amDir) + '</span>，只搬账号凭据（不搬反代/中转配置）。</p>' +
        '<div class="imp-list">' + amList.map(a => {
          const tags = [a.plan || '—', (a.models || 0) + ' 模型'];
          if (a.disabled) tags.push('已禁用');
          if (a.banned) tags.push('已封禁');
          if (a.validation_blocked) tags.push('需验证');
          return '<div class="imp-row"><div style="min-width:0"><b class="mono">' + esc(a.email) + '</b>' +
            '<div class="muted" style="font-size:11.5px">' + esc(tags.join(' · ')) + '</div></div>' +
            '<button class="am-btn-ghost" data-email="' + esc(a.email) + '"' +
            ' onclick="importApply(\'am\', this)">导入</button></div>';
        }).join('') + '</div>' +
        '<div style="margin-top:12px"><button class="primary" onclick="importApply(\'am\', this)">全部导入（' + amList.length + '）</button></div>'
      : '<div class="empty">没有检测到 Antigravity-Manager 账号库（' + esc(amDir || '~/.antigravity_tools') + '）</div>';
  } else if (addTab === 'ccswitch') {
    pane = (src.ccswitch && src.ccswitch.length)
      ? '<div class="imp-row"><div><b>cc-switch 账号库</b>' +
        '<div class="muted mono" style="font-size:11px;word-break:break-all">' + esc(src.ccswitch[0]) + '</div></div>' +
        '<button class="primary" onclick="importApply(\'ccswitch\', this)">全部导入</button></div>'
      : '<div class="empty">没有检测到 cc-switch 的 agy 账号库</div>';
  } else if (addTab === 'full') {
    pane = '<p class="muted" style="font-size:12.5px;margin:2px 0 10px">粘贴 agy-switch 全状态导出文件，可恢复备注、优先级、停用状态、顺序、设置与当前账号。</p>' +
      '<textarea id="fullJson" class="ta" placeholder=\'{"format":"agy-switch","version":1,"accounts":[...]}\'></textarea>' +
      '<div style="display:flex;gap:8px;align-items:center;margin-top:10px;flex-wrap:wrap">' +
      '<select id="fullMode"><option value="merge">合并导入（保留本机现有账号）</option><option value="replace">完整覆盖（替换整个账号库）</option></select>' +
      '<label style="font-size:12px;color:var(--muted)"><input id="fullOverwrite" type="checkbox"> 允许更新同号账号</label>' +
      '<button onclick="previewFullImport(this)">检查文件</button>' +
      '<button class="primary" onclick="importFullApply(this)">开始导入</button></div>' +
      '<div id="fullPreview" class="notice" style="display:none"></div>';
  } else {
    pane = '<p class="muted" style="font-size:12.5px;margin:2px 0 10px">粘贴单个或批量账号凭据 JSON；完整账号库恢复请用上方「完整恢复」。</p>' +
      '<textarea id="batchJson" class="ta" placeholder=\'[{"token":{"access_token":"ya29...","refresh_token":"1//..."},"id_token_email":"user@example.com"}]\'></textarea>' +
      '<div style="margin-top:10px"><button class="primary" onclick="importApply(\'batch\', this)">导入</button></div>';
  }
  showModal('<h3>添加 Antigravity 账号<button class="close" onclick="closeModal()">关闭</button></h3>' +
    '<div class="tabs2" style="margin-bottom:14px">' +
      tabBtn('oauth', '登录新账号') + tabBtn('live', '从 agy 导入') +
      tabBtn('ccswitch', '从 cc-switch 导入') + tabBtn('am', '从 AM 导入') +
      tabBtn('full', '完整恢复') + tabBtn('batch', '批量粘贴') +
    '</div>' + pane);
}
async function startAddFlow() {
  try {
    const r = await postJSON('/api/add/start', {});
    showModal('<h3>登录新账号<button class="close" onclick="closeModal()">关闭</button></h3>' +
      '<p class="muted" style="font-size:12.5px">在浏览器里完成 Google 授权，成功后自动导入。</p>' +
      '<input class="urlbox mono" readonly spellcheck="false" autocomplete="off" onclick="this.select()"' +
        ' title="点一下全选；地址很长，请用「复制链接」而不是拖选，避免把换行一起复制走" value="' + esc(r.auth_url) + '">' +
      '<div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap">' +
        '<button class="primary" data-url="' + esc(r.auth_url) + '" onclick="window.open(this.dataset.url,\'_blank\',\'noopener\')">打开授权页</button>' +
        '<button data-url="' + esc(r.auth_url) + '" onclick="copyCmd(this.dataset.url)">复制链接</button>' +
        '<button onclick="startAddFlow()" title="旧链接 10 分钟后过期，或粘贴出错时重新生成一条">重新生成链接</button>' +
      '</div>' +
      '<p class="muted" style="font-size:12px;margin-top:10px">等待授权中…（最多 10 分钟）</p>' +
      '<div id="cbHint" class="muted" style="font-size:12px;margin-top:8px;display:none"></div>' +
      '<div style="margin-top:12px;border-top:1px solid var(--line);padding-top:12px">' +
        '<div class="muted" style="font-size:12px;margin-bottom:6px">浏览器回调没有自动完成？（例如地址栏停在 ' +
          '<span class="mono">127.0.0.1:端口/oauth-callback...</span>）把整条地址粘贴到这里，手动完成登录：</div>' +
        '<input id="cbUrl" class="ta" style="min-height:38px;height:38px" placeholder="http://127.0.0.1:xxxxx/oauth-callback?state=...&code=...">' +
        '<div style="margin-top:8px"><button class="primary" data-flow="' + esc(r.flow_id) + '" onclick="completeAddFlow(this.dataset.flow)">粘贴完成登录</button></div>' +
      '</div>');
    pollAdd(r.flow_id);
  } catch (e) { toast('启动登录失败：' + e.message, true); }
}
function fullImportBody(dryRun) {
  const json = (($('#fullJson') || {}).value || '').trim();
  if (!json) { toast('先粘贴全状态导出文件', true); return null; }
  return {
    kind: 'full', json,
    mode: (($('#fullMode') || {}).value || 'merge'),
    overwrite: !!(( $('#fullOverwrite') || {}).checked),
    dry_run: !!dryRun
  };
}
async function previewFullImport(btn) {
  const body = fullImportBody(true);
  if (!body) return;
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '检查中…'; }
  try {
    const r = await postJSON('/api/import/apply', body);
    const box = $('#fullPreview');
    if (box) {
      box.style.display = '';
      box.innerHTML = '共 ' + r.total + ' 个账号：新增 ' + (r.added || []).length +
        '，更新 ' + (r.updated || []).length + '，跳过 ' + (r.skipped || []).length +
        '，缺凭据 ' + (r.missing_creds || []).length + '。' +
        (r.mode === 'replace' ? '完整覆盖会恢复设置和当前账号。' : '合并导入不会改变本机设置和当前账号。');
    }
  } catch (e) {
    const box = $('#fullPreview');
    if (box) { box.style.display = ''; box.textContent = '检查失败：' + e.message; }
  }
  if (btn) { btn.disabled = false; btn.textContent = old; }
}
async function importFullApply(btn) {
  const body = fullImportBody(false);
  if (!body) return;
  if (body.mode === 'replace' && !confirm('完整覆盖会替换整个账号库、设置和当前账号。确定继续？')) return;
  if (body.mode === 'merge' && !confirm('按当前选项合并导入全状态账号库？')) return;
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '导入中…'; }
  try {
    const r = await postJSON('/api/import/apply', body);
    closeModal();
    toast('导入完成：新增 ' + (r.added || []).length + '，更新 ' + (r.updated || []).length +
      '，跳过 ' + (r.skipped || []).length + '，缺凭据 ' + (r.missing_creds || []).length);
    await refreshState();
  } catch (e) {
    toast('导入失败：' + e.message, true);
    if (btn) { btn.disabled = false; btn.textContent = old; }
  }
}
async function importApply(kind, btn) {
  const body = { kind };
  if (kind === 'am' && btn && btn.dataset && btn.dataset.email) {
    body.emails = [btn.dataset.email];
  }
  if (kind === 'batch') {
    body.json = (($('#batchJson') || {}).value || '').trim();
    if (!body.json) { toast('先粘贴 JSON', true); return; }
  }
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '导入中…'; }
  try {
    const r = await postJSON('/api/import/apply', body);
    const list = r.added || [];
    const skip = r.skipped || [];
    closeModal();
    toast(list.length
      ? '已导入：' + list.join('、') + (skip.length ? '（跳过已存在 ' + skip.length + ' 个）' : '')
      : (skip.length ? '没有新增：' + skip.length + ' 个账号已在本机账号库' : '没有新增账号'));
    await refreshState();
  } catch (e) {
    toast('导入失败：' + e.message, true);
    if (btn) { btn.disabled = false; btn.textContent = old; }
  }
}
function pollAdd(flow) {
  let tries = 0;
  const timer = setInterval(async () => {
    tries++;
    try {
      const r = await api('/api/add/poll?flow=' + encodeURIComponent(flow));
      if (r.status === 'ok') {
        clearInterval(timer);
        closeModal();
        toast('已添加 ' + (r.email || '账号'));
        await refreshState();
      } else if (r.status === 'error') {
        clearInterval(timer);
        const hint = $('#cbHint');
        if (hint) {
          hint.style.display = 'block';
          hint.style.color = 'var(--amber)';
          hint.textContent = '自动登录未完成：' + (r.error || '') + '。可以重新登录，或把地址栏里的回调地址粘贴到下方手动完成。';
        } else {
          closeModal();
          toast('登录失败：' + (r.error || ''), true);
        }
      } else if (r.manual) {
        const hint = $('#cbHint');
        if (hint) {
          hint.style.display = 'block';
          hint.textContent = '暂时没收到浏览器回调（服务重启过或浏览器没回来）。可以继续等，或把地址栏里的回调地址粘贴到下方手动完成。';
        }
      } else if (tries > 400) { clearInterval(timer); }
    } catch (e) {
      clearInterval(timer);
      const hint = $('#cbHint');
      if (hint) { hint.style.display = 'block'; hint.style.color = 'var(--amber)'; hint.textContent = '轮询失败：' + e.message; }
    }
  }, 1500);
}
async function completeAddFlow(flow) {
  const el = $('#cbUrl');
  const url = ((el && el.value) || '').trim();
  if (!url) { toast('先把浏览器地址栏里的回调 URL 粘贴进来', true); return; }
  try {
    const r = await postJSON('/api/add/complete', { flow, url });
    closeModal();
    toast('已添加 ' + (r.email || '账号'));
    await refreshState(true);
  } catch (e) { toast('完成登录失败：' + e.message, true); }
}

