/* ============================== 仪表盘 ============================== */
function renderDashboard() {
  const st = STATE.data;
  if (!st) return;
  const accs = st.accounts || [];
  const usable = accs.filter(a => !a.ineligible_reason && !a.disabled && a.agy_eligible !== false);
  const agyBlocked = accs.filter(a => a.agy_eligible === false);
  const liveAcct = accs.find(a => a.is_live) || null;
  const rec = st.recommend || {};

  // ---- 与 AM 一致：按「每个账号最优先的 Gemini / Claude 模型」取剩余比例 ----
  function pickPools(a) {
    const q = a.quota_flat || [];
    const g = q.find(b => /gemini/i.test(b.id || '') && !/weekly|周/.test(b.id || ''));
    const c = q.find(b => /(3p|claude)/i.test(b.id || '') && !/weekly|周/.test(b.id || ''));
    return { g: g || null, c: c || null };
  }
  function pickBars(a) {
    const ms = a.models_flat || [];
    const pick = re => ms.find(m => re.test(m.label || ''));
    const pools = pickPools(a);
    return {
      g: pick(/Gemini.*(Neon|Argon)/i) || pick(/Gemini.*Pro/i) || pick(/^Gemini/i) || pools.g,
      c: pick(/Claude/i) || pools.c,
    };
  }
  const bestOf = key => usable.slice().sort((x, y) => {
    const bx = pickBars(x)[key], by = pickBars(y)[key];
    return (by ? by.remaining : -1) - (bx ? bx.remaining : -1);
  })[0] || null;
  // 优先用后端推荐（5H+周额度取小、带优先级决胜），拿不到再退回前端粗排
  const recAcct = k => { const r = rec[k]; return r ? (usable.find(a => a.id === r.id) || null) : null; };
  const bestG = recAcct('gemini') || bestOf('g'), bestC = recAcct('claude') || bestOf('c');
  const bestOverall = recAcct('overall') || usable.slice().sort((x, y) => {
    const bx = pickBars(x), by = pickBars(y);
    const score = b => {
      const vals = [b.g, b.c].filter(Boolean).map(v => Number(v.remaining) || 0);
      return vals.length ? Math.min.apply(null, vals) : -1;
    };
    return score(by) - score(bx);
  })[0] || null;
  const pct = v => v == null ? '—' : Math.round(v * 100) + '%';
  const pctNum = v => v == null ? 0 : Math.round(v * 100);

  const greetingName = (liveAcct && liveAcct.name) ? liveAcct.name
    : (liveAcct ? String(liveAcct.email || '').split('@')[0] : '用户');

  // ---- 生态健康（对齐 AM：可用/健康可用率/资产率/风控）----
  const ecoCls = a => (a.agy_eligible === false || a.ineligible_reason) ? 'bad'
    : (a.disabled ? 'off'
    : (a.requires_reauth || a.expired) ? 'bad'
    : ((a.quota_flat || []).some(b => b.remaining != null)
      ? (Math.min.apply(null, (a.quota_flat || []).map(b => b.remaining).filter(v => v != null)) < 0.2 ? 'warn' : 'ok')
      : 'off'));
  const ecoBuckets = { ok: 0, warn: 0, bad: 0, off: 0 };
  accs.forEach(a => { ecoBuckets[ecoCls(a)] += 1; });
  const ecoLegend = [['ok', '正常', 'var(--green)'], ['warn', '额度紧张 (&lt;20%)', 'var(--amber)'],
                     ['off', '停用/未知', '#94a3b8'], ['bad', '无权限', 'var(--red)']]
    .map(([k, label, color]) =>
      '<div class="row"><span class="sw" style="background:' + color + '"></span>' + label +
      '<b>' + ecoBuckets[k] + '</b></div>').join('');
  const eco = ecoMetrics(accs, usable);
  const ecoTone = v => v == null ? '' : (v >= 0.5 ? 'ok' : v >= 0.2 ? 'warn' : 'bad');
  const famCooling = usable.filter(a => ['Gemini', 'Claude/GPT'].some(f => {
    const bs = famBuckets(a, f), wk = bs.find(isWeeklyBucket), h5 = bs.find(b => !isWeeklyBucket(b));
    return h5 && h5.remaining === 0 && wk && wk.remaining > 0;
  })).length;
  const famTripped = usable.filter(a => ['Gemini', 'Claude/GPT'].some(f => {
    const b = famBuckets(a, f).find(isWeeklyBucket);
    return b && b.remaining === 0;
  })).length;
  const ecoPanel = '<div class="am-panel">' +
    '<div class="am-panel-h">' + icon('gauge') + '<span>账号生态健康</span>' +
      '<span class="sub-inline">' + accs.length + ' 个账号 · ' + usable.length + ' 可用</span></div>' +
    '<div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap">' +
      donutSVG(accs.length, [
        { value: ecoBuckets.ok, color: '#10b981' },
        { value: ecoBuckets.warn, color: '#f59e0b' },
        { value: ecoBuckets.off, color: '#94a3b8' },
        { value: ecoBuckets.bad, color: '#f43f5e' }], '账号总数') +
      '<div class="legend" style="min-width:132px">' + ecoLegend + '</div>' +
      '<div class="eco-grid" style="flex:1;min-width:330px">' +
        '<div class="eco-cell"><b class="ok">' + eco.ok + '/' + eco.total + '</b><span class="l">可用账号</span>' +
          '<span class="s">健康可用率 ' + pct(eco.rate) + '</span></div>' +
        '<div class="eco-cell"><b class="' + ecoTone(eco.asset) + '">' + pct(eco.asset) + '</b><span class="l">资产率</span>' +
          '<span class="s">可用账号综合加权</span></div>' +
        '<div class="eco-cell"><b class="' + (eco.risk ? 'bad' : 'ok') + '">' + (eco.risk ? eco.risk + ' 异常' : '全绿') +
          '</b><span class="l">风控</span><span class="s">' +
          (eco.risk ? '需处理风控 / 重新登录' : '✓ 零风控异常账号') + '</span></div>' +
        '<div class="eco-cell"><b>' + famCooling + ' · ' + famTripped + '</b><span class="l">冷却 · 熔断</span>' +
          '<span class="s">5H 冷却 / 周额度耗尽</span></div>' +
      '</div>' +
    '</div></div>';
  // ---- 族卡（综合加权 / 5H / 周 + 充足度徽标）----
  const famCard = (name, tone, iconName) => {
    const ag = famAgg(usable, name);
    const ref = usable.find(a => famBuckets(a, name).length) || null;
    const badge = famBadge(ag.weighted);
    const ms = ag.models.slice(0, 4);
    const extra = [];
    if (ag.cooling) extra.push(UI_LANG === 'en' ? '5H cooldown × ' + ag.cooling : '5H 冷却 ' + ag.cooling + ' 个');
    if (ag.tripped) extra.push(UI_LANG === 'en' ? 'Weekly quota exhausted × ' + ag.tripped : '周额度熔断 ' + ag.tripped + ' 个');
    return '<div class="am-panel famcard">' +
      '<div class="fhead"><span class="am-stat-ico ' + tone + '">' + icon(iconName) + '</span>' +
        '<span class="nm">' + esc(ref ? famTitle(ref, name) : name) + (UI_LANG === 'en' ? ' models' : ' 模型') + '</span>' +
        '<span class="badge ' + badge[1] + '">' + badge[0] + '</span></div>' +
      '<div class="fmetrics">' +
        '<div class="fmetric"><b>' + pct(ag.weighted) + '</b><span>综合加权</span></div>' +
        '<div class="fmetric"><b>' + pct(ag.h5) + '</b><span>5H 滚动</span></div>' +
        '<div class="fmetric"><b>' + pct(ag.weekly) + '</b><span>7 天周配额</span></div>' +
      '</div>' +
      '<div class="fmodels">' + (ms.length
        ? (UI_LANG === 'en'
          ? 'Includes ' + esc(ms.join(' · ')) + (ag.models.length > ms.length ? ' and ' + ag.models.length + ' models' : '')
          : '包含 ' + esc(ms.join(' · ')) + (ag.models.length > ms.length ? ' 等 ' + ag.models.length + ' 个模型' : ''))
        : (UI_LANG === 'en' ? 'No model quota data yet' : '暂无模型额度数据')) + '</div>' +
      '<div class="fnote" style="color:' + (extra.length ? 'var(--amber)' : 'var(--green)') + '">' +
        (extra.length ? extra.join(' · ') : '✓ 无冷却 / 无熔断') + '</div>' +
      '</div>';
  };

  // 当前账号：与 AM 一致，2 个族 × 2 个窗口（5H + 周），带倒计时
  function famPills(a) {
    return familyGroups(a).map(f =>
      '<div class="fam"><div class="fl"><span class="dotm ' + f.dot + '"></span>' + esc(famTitle(a, f.name)) + '</div>' +
      f.items.map(famRow).join('') + '</div>').join('');
  }
  const curPanel = '<div class="am-panel">' +
    '<div class="am-panel-h">' + ICO.check + '<span>当前账号</span>' +
      (liveAcct && tierOf(liveAcct) ? '<span class="pbadge">' + tierOf(liveAcct) + '</span>' : '') +
      '<span class="sub-inline" style="margin-left:auto">agy CLI</span></div>' +
    (liveAcct ?
      '<div class="am-cur-mail">' + icon('mail') + '<span>' + esc(liveAcct.email) + '</span></div>' +
      ((liveAcct.quota_flat || []).length
        ? famPills(liveAcct)
        : '<div class="muted" style="font-size:12px">额度刷新中…</div>') +
      '<button class="am-btn-line" onclick="go(\'accounts\')">' + (UI_LANG === 'en' ? 'Switch account' : '切换账号') + '</button>'
      : '<div class="empty">未检测到 agy 登录凭据</div>') +
    '</div>';

  const bestRow = (b, tone, label) => {
    if (!b) return '<div class="am-best ' + tone + '"><span class="lbl">' + label + '</span><span class="muted">暂无可用账号</span></div>';
    const bar = pickBars(b)[tone === 'green' ? 'g' : 'c'];
    return '<div class="am-best ' + tone + '">' +
      '<span class="lbl">' + label + '</span>' +
      '<span class="mail">' + esc(b.email) + '</span>' +
      '<span class="chip">' + pctNum(bar ? bar.remaining : null) + '%</span></div>';
  };
  const isBestLive = !!(bestOverall && liveAcct && bestOverall.id === liveAcct.id);
  const recPanel = '<div class="am-panel">' +
    '<div class="am-panel-h">' + ICO.swap + '<span>最佳账号推荐</span></div>' +
    bestRow(bestG, 'green', '用于 Gemini') +
    bestRow(bestC, 'blue', '用于 Claude') +
    '<button class="am-btn-primary" ' + ((bestOverall && !isBestLive) ? 'data-id="' + esc(bestOverall.id) + '" onclick="switchTo(this.dataset.id, this)"' : 'disabled') +
      '>' + (isBestLive
        ? (UI_LANG === 'en' ? 'Current is best overall' : '当前已是综合最佳')
        : (UI_LANG === 'en' ? 'Switch to best overall' : '一键切换最佳')) +
      (bestOverall && bestOverall.email ? '<span style="font-weight:400;margin-left:6px;opacity:.9">· ' + esc(bestOverall.email) + '</span>' : '') +
      '</button>' +
    (agyBlocked.length
      ? '<div class="muted" style="font-size:11px;margin-top:9px;line-height:1.5">' + (UI_LANG === 'en' ? 'Skipped ' : '已跳过 ') + agyBlocked.length +
        (UI_LANG === 'en' ? ' agy-ineligible accounts: ' : ' 个 agy 不可用账号：') + esc(agyBlocked.map(a => a.email).join('、')) + '</div>'
      : '') +
    '</div>';

  const ctaBars = '<div class="am-cta-row">' +
    '<a class="am-cta indigo" href="#/accounts"><span>查看所有账号</span>' + icon('arrow') + '</a>' +
    '<a class="am-cta purple" href="javascript:void(0)" onclick="exportAccounts()"><span>导出账号数据</span>' + icon('download') + '</a>' +
    '<a class="am-cta" href="#/usage"><span>用量统计</span>' + icon('arrow') + '</a>' +
    '<a class="am-cta" href="#/requests"><span>请求日志</span>' + icon('arrow') + '</a>' +
    '</div>';

  const rv = st.switch_reverted;
  const revertBanner = (rv && rv.active)
    ? '<div class="notice" style="border-color:#5b2525;color:var(--red);margin-bottom:14px">' +
      '<b>切换已被旧会话撤销</b>：你切到 <b>' + esc(rv.expected) + '</b>，但运行中的旧 agy 会话把凭据写回了 ' +
      esc(rv.actual || '未知账号') + '。想让新账号立即生效：把 agy 跑进 tmux 后点「重启 agy 会话」可原窗口续接重启；' +
      '裸终端在原窗口退出后运行 <span class="mono">agy -c</span>。</div>'
    : '';

  $('#page-dashboard').innerHTML = revertBanner +
    '<div class="am-dash-head">' +
      '<h1 class="am-hello">' + (UI_LANG === 'en' ? 'Hello, ' : '你好，') + '<span data-no-i18n>' + esc(greetingName) + '</span></h1>' +
      '<div class="am-head-actions">' +
        '<button class="am-btn-ghost" onclick="addAccount()">＋ 添加账号</button>' +
        '<button class="am-btn-primary" onclick="refreshQuota(this)">刷新配额</button>' +
      '</div>' +
    '</div>' +
    ecoPanel +
    '<div class="am-2col" style="margin-top:12px">' + curPanel + recPanel + '</div>' +
    '<div class="am-2col" style="margin-top:12px">' +
      famCard('Gemini', 'green', 'sparkles') + famCard('Claude/GPT', 'cyan', 'gauge') + '</div>' +
    ctaBars +
    dashConvSection();
}


function dashConvSection() {
  const st = STATE.data || {};
  const convs = st.conversations || [];
  if (!convs.length) return '';
  const rows = convs.slice(0, 3).map(c =>
    '<div class="switch-row"><div><div class="t" data-no-i18n>' + esc(c.title || (UI_LANG === 'en' ? '(Untitled)' : '(无标题)')) + '</div>' +
    '<div class="d">' + esc(c.modified_text) + ' · ' +
      (UI_LANG === 'en' ? (c.steps + ' steps · session ' + esc(c.short)) : (c.steps + ' 步 · 会话 ' + esc(c.short))) + '</div></div>' +
    '<div class="ctrl"><button onclick="openConversation(' + jsArg(c.id) + ')">阅读</button>' +
    '<button onclick="openTerminal(' + jsArg(c.id) + ', this)">开新会话</button>' +
    '<button onclick="copyCmd(' + jsArg('agy --conversation ' + shQuote(c.id)) + ')">复制命令</button></div></div>').join('');
  return '<div class="am-panel" style="margin-top:12px">' +
    '<div class="am-panel-h">' + icon('mail') + '<span>对话续接</span>' +
    '<span class="sub-inline">切号不丢历史 · agy 本地会话库</span></div>' + rows +
    '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px">' +
      '<button class="am-btn-ghost" onclick="openTerminal(\'\', this)">' + (UI_LANG === 'en' ? 'New session (resume latest)' : '开新会话（续接最近对话）') + '</button>' +
      '<button class="am-btn-ghost" onclick="showConversations()">查看全部对话</button></div>' +
    '<div class="notice" style="margin-top:2px">' + (UI_LANG === 'en' ? 'After switching, run ' : '切换账号后运行 ') +
    '<span class="mono">agy -c</span>' + (UI_LANG === 'en' ? ' or ' : ' 或 ') +
    '<span class="mono">agy --conversation &lt;ID&gt;</span>' +
    (UI_LANG === 'en'
      ? ' to continue the same conversation under the new account; history is account-independent.</div>'
      : ' 即可在新账号下继续同一段对话；历史不随账号变化。</div>') +
    '</div>';
}

const ICO = {
  info: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r=".9" fill="currentColor" stroke="none"/></svg>',
  swap: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h13l-3-3"/><path d="M20 16H7l3 3"/></svg>',
  copy: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5.5A1.5 1.5 0 0 1 6.5 4H15"/></svg>',
  trash: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16"/><path d="M9.5 7V5.2A1.2 1.2 0 0 1 10.7 4h2.6a1.2 1.2 0 0 1 1.2 1.2V7"/><path d="M6.5 7l.9 12.2A1.3 1.3 0 0 0 8.7 20.5h6.6a1.3 1.3 0 0 0 1.3-1.3L17.5 7"/></svg>',
  check: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 12.5l5 5L20 6.5"/></svg>',
  retry: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/></svg>',
  pause: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5v14"/><path d="M15 5v14"/></svg>',
  play: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4.5v15l12-7.5z"/></svg>'
};
function oneLine(s) {
  return esc(String(s || '').replace(/\s+/g, ' ').trim());
}
function quotaValueLine(a) {
  const v = a && a.weekly_value;
  if (!v) return '';
  return '<div class="quota-value" title="按订阅价折算，非官方计价 · 价格表 ' + esc(v.price_version || '') + '">' +
    '≈ $' + Number(v.weekly_value_usd || 0).toFixed(2) + ' · ¥' + Number(v.weekly_value_cny || 0).toFixed(2) +
    ' · ≈' + fmtTokens(v.token_equivalent) + ' tok</div>';
}
/* ---- AM 对齐：每账号 4 个窗口（2 族 × 5H/周）+ 模型芯片 + 行内操作 ---- */
function miniWindows(a) {
  const fams = familyGroups(a);
  if (!fams.length) return '<span class="muted">—</span>';
  return fams.map(f => {
    const cells = f.items.map(b => {
      const win = isWeeklyBucket(b) ? '周' : '5H';
      const p = (b.disabled || b.remaining == null) ? null : Math.round(b.remaining * 100);
      const cls = quotaColor(p);
      const cd = b.reset ? resetCompact(b.reset) : '';
      return '<span class="mw">' + win + ' <b class="' + cls + '">' +
        (b.disabled || p == null ? '—' : p + '%') + '</b>' +
        (cd ? ' <i>' + esc(cd) + '</i>' : '') + '</span>';
    }).join('');
    return '<div class="mwfam"><span class="dotm ' + f.dot + '"></span>' +
      '<span class="nm">' + esc(f.name) + '</span>' + cells + '</div>';
  }).join('');
}
function orgBadges(a) {
  const out = [];
  if (a.group) out.push('<span class="tag info" data-no-i18n>' + esc(a.group) + '</span>');
  (a.tags || []).slice(0, 3).forEach(t => out.push('<span class="tag" data-no-i18n>' + esc(t) + '</span>'));
  return out.join('');
}
function acctChips(a) {
  const out = [];
  familyGroups(a).forEach(f => ((f.items[0] && f.items[0].models) || []).forEach(m => {
    if (out.indexOf(m) < 0) out.push(m);
  }));
  if (!out.length) return '';
  const show = out.slice(0, 3);
  return '<div class="achips">' + show.map(m => '<span class="achip">' + esc(m) + '</span>').join('') +
    (out.length > show.length ? '<span class="achip">+' + (out.length - show.length) + '</span>' : '') + '</div>';
}
async function refreshOne(id, btn) {
  if (btn) btn.disabled = true;
  try {
    await postJSON('/api/quota/refresh?id=' + encodeURIComponent(id), {});
    toast('已刷新该账号额度');
    await refreshState();
  } catch (e) { toast('刷新失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
async function toggleDisabledRow(id, value, btn) {
  try {
    await postJSON('/api/account/update', { id: id, disabled: value });
    toast(value ? '已停用（不再参与推荐）' : '已恢复');
    await refreshState();
  } catch (e) { toast('操作失败：' + e.message, true); if (btn) btn.disabled = false; }
}

function fam5hRemaining(a, fam) {
  if (!a || typeof famBuckets !== 'function') return -1;
  const famKey = fam === 'gemini' ? 'Gemini' : (fam === 'claude' ? 'Claude/GPT' : fam);
  const list = famBuckets(a, famKey) || [];
  const shortB = list.filter(b => typeof isWeeklyBucket === 'function' ? !isWeeklyBucket(b) : true);
  if (shortB.length) {
    let sum = 0, cnt = 0;
    for (const b of shortB) {
      if (!b) continue;
      let p = NaN;
      if (b.disabled) {
        p = 0;
      } else if (b.remaining != null) {
        p = Number(b.remaining) * 100;
      } else if (b.remaining_pct != null) {
        p = Number(b.remaining_pct);
      } else if (b.percentage != null) {
        p = Number(b.percentage);
      }
      if (Number.isFinite(p)) {
        sum += p;
        cnt += 1;
      }
    }
    if (cnt > 0) return sum / cnt;
  }
  if (typeof famWeighted === 'function') {
    const w = famWeighted(a, famKey);
    if (w != null && Number.isFinite(Number(w))) return Number(w) * 100;
  }
  return -1;
}

function accountOverallScore(a) {
  if (!a) return -1000;
  if (a.disabled || (typeof isAbnormal === 'function' && isAbnormal(a))) return -1000;
  const g = fam5hRemaining(a, 'gemini');
  const c = fam5hRemaining(a, 'claude');
  if (g >= 0 && c >= 0) return (g + c) / 2;
  if (g >= 0) return g;
  if (c >= 0) return c;
  return -1;
}

function accountRecentTs(a) {
  if (!a) return 0;
  const cLast = a.calls && Number(a.calls.last);
  if (Number.isFinite(cLast) && cLast > 0) return cLast;
  const lUsed = Number(a.last_used);
  return Number.isFinite(lUsed) && lUsed > 0 ? lUsed : 0;
}

function sortAccountsList(list, mode, asc) {
  if (!mode || mode === 'default') return list;
  const dir = asc ? 1 : -1;
  return list
    .map((item, idx) => ({ item, idx }))
    .sort((x, y) => {
      const a = x.item, b = y.item;
      let cmp = 0;
      if (mode === 'email') {
        const ea = String(a.email || a.id || '').toLowerCase();
        const eb = String(b.email || b.id || '').toLowerCase();
        cmp = ea.localeCompare(eb) * dir;
      } else if (mode === 'gemini') {
        cmp = (fam5hRemaining(a, 'gemini') - fam5hRemaining(b, 'gemini')) * dir;
      } else if (mode === 'claude') {
        cmp = (fam5hRemaining(a, 'claude') - fam5hRemaining(b, 'claude')) * dir;
      } else if (mode === 'recent') {
        cmp = (accountRecentTs(a) - accountRecentTs(b)) * dir;
      } else {
        cmp = (accountOverallScore(a) - accountOverallScore(b)) * dir;
      }
      return cmp !== 0 ? cmp : (x.idx - y.idx);
    })
    .map(w => w.item);
}

function setAccountSort(mode, toggleDir) {
  const next = mode || 'default';
  if (toggleDir && accountSort === next && next !== 'default') {
    accountSortAsc = !accountSortAsc;
  } else {
    accountSort = next;
    accountSortAsc = (next === 'email');
  }
  accountPage = 1;
  try {
    localStorage.setItem('agy_accounts_sort', accountSort);
    localStorage.setItem('agy_accounts_sort_asc', accountSortAsc ? '1' : '0');
  } catch (e) {}
  renderAccounts();
}

function setAccountPage(p) {
  const num = parseInt(p, 10);
  accountPage = Number.isFinite(num) && num >= 1 ? num : 1;
  renderAccounts();
}

function toggleAccountShowAll() {
  accountShowAll = !accountShowAll;
  accountPage = 1;
  renderAccounts();
}

function renderAccounts() {
  const st = STATE.data;
  if (!st) return;
  const qv = location.hash.split('?')[1] || '';
  if (qv.indexOf('view=list') >= 0) accountView = 'list';
  const am = /add=(oauth|live|ccswitch|batch|am)/.exec(qv);
  if (am) setTimeout(() => addAccount(am[1]), 80);
  const cvm = /conv=([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/.exec(qv);
  if (cvm && !window.__convOpened) { window.__convOpened = 1; setTimeout(() => openConversation(cvm[1]), 500); }
  const dm = /detail=([^&]+)/.exec(qv);
  if (dm) {
    let id = decodeURIComponent(dm[1]);
    const target = (st.accounts || []).find(x => x.id === id || x.email === id || x.id.indexOf(id) === 0);
    if (target) setTimeout(() => showDetail(target.id), 60);
  }
  const fm = /filter=(all|ok|low|bad|fail)/.exec(qv);
  if (fm) accountFilter = fm[1];
  if (qv.indexOf('view=grid') >= 0) accountView = 'grid';
  let accs = (st.accounts || []).slice();
  const agyBad = a => a.agy_eligible === false;
  const searchBase = accs.slice();  // 筛选计数基于全集，不受当前状态筛选影响
  if (accountFilter === 'low') {
    accs = accs.filter(a => ['额度紧张', '部分额度用尽'].includes(statusOf(a).text));
  } else if (accountFilter === 'fail') {
    accs = accs.filter(a => ['额度拉取失败', '额度未知', '已停用'].includes(statusOf(a).text));
  } else if (accountFilter === 'bad') {
    accs = accs.filter(isAbnormal);
  } else if (accountFilter.indexOf('tier:') === 0) {
    const tk = accountFilter.slice(5);
    accs = accs.filter(a => tierKind(a) === tk);
  } else if (accountFilter === 'ok') {
    // 「可用」= 没被封/没停用/不需要重登/agy 可调度；额度紧张仍算可用（低配额是它的子集）
    accs = accs.filter(a => !a.ineligible_reason && !a.disabled && !a.requires_reauth && !agyBad(a));
  }
  accs = sortAccountsList(accs, accountSort, accountSortAsc);
  const totalAll = (st.accounts || []).length;
  const totalFiltered = accs.length;
  const pageSize = typeof ACCOUNT_PAGE_SIZE === 'number' && ACCOUNT_PAGE_SIZE > 0 ? ACCOUNT_PAGE_SIZE : 12;
  const totalPages = Math.max(1, Math.ceil(totalFiltered / pageSize));
  if (!Number.isFinite(accountPage) || accountPage < 1) accountPage = 1;
  if (accountPage > totalPages) accountPage = totalPages;
  const shouldPaginate = totalFiltered > pageSize && !accountShowAll;
  const startIdx = shouldPaginate ? (accountPage - 1) * pageSize : 0;
  const endIdx = shouldPaginate ? Math.min(totalFiltered, startIdx + pageSize) : totalFiltered;
  const pageAccs = shouldPaginate ? accs.slice(startIdx, endIdx) : accs;
  const manualOrderDisabled = accountSort !== 'default';
  const visibleIds = new Set(accs.map(a => a.id));
  for (const id of Array.from(acctSel)) {
    if (!visibleIds.has(id)) acctSel.delete(id);
  }
  const cards = pageAccs.map(a => {
    const s = statusOf(a);
    const pools = poolBars(a) ||
      '<div class="fam"><div class="muted" style="font-size:12px;padding:8px 0">额度刷新中…</div></div>';
    // 每个账号统一展示完整的 2 族 × 2 窗口池额度（5H + 周），不再提供信息更少的模型模式。
    const body = a.ineligible_reason
      ? '<div class="inelig"><b>⛔ 账号无权限</b><span>' +
          esc(shortInelig(a.ineligible_reason, a.ineligible_code)) + '</span>' + verifyBtn(a) + '</div>' +
          (poolBars(a) ? quotaValueLine(a) + poolBars(a) : '')
      : quotaValueLine(a) + pools;
    const when = (a.calls && a.calls.last_text) ? oneLine(a.calls.last_text) : '从未使用';
    const icos =
      '<button class="icobtn" title="账号详情" data-id="' + esc(a.id) + '" onclick="showDetail(this.dataset.id)">' + ICO.info + '</button>' +
      '<button class="icobtn" title="刷新此账号额度" data-id="' + esc(a.id) + '" onclick="refreshOne(this.dataset.id, this);event.stopPropagation()">' + ICO.retry + '</button>' +
      '<button class="icobtn" title="' + (a.disabled ? '启用此账号' : '停用此账号（不再参与推荐）') + '" data-id="' + esc(a.id) + '" data-off="' + (a.disabled ? '0' : '1') + '" onclick="toggleDisabledRow(this.dataset.id, this.dataset.off === \'1\', this);event.stopPropagation()">' + (a.disabled ? ICO.play : ICO.pause) + '</button>' +
      (a.is_live
        ? '<button class="icobtn switchbtn" disabled title="当前使用中">当前</button>'
        : '<button class="icobtn switchbtn" title="切换到此账号" data-id="' + esc(a.id) + '" onclick="switchTo(this.dataset.id, this)">切换</button>') +
      '<button class="icobtn" title="复制切号命令" data-email="' + esc(a.email) + '" onclick="copySwitchCmd(this.dataset.email);event.stopPropagation()">' + ICO.copy + '</button>' +
      '<button class="icobtn"' + (manualOrderDisabled ? ' disabled' : '') + ' title="' + esc(manualOrderDisabled ? L('默认顺序下可调整', 'Available in default order') : '上移') + '" onclick="moveAccount(' + jsArg(a.id) + ', -1);event.stopPropagation()">↑</button>' +
      '<button class="icobtn"' + (manualOrderDisabled ? ' disabled' : '') + ' title="' + esc(manualOrderDisabled ? L('默认顺序下可调整', 'Available in default order') : '下移') + '" onclick="moveAccount(' + jsArg(a.id) + ', 1);event.stopPropagation()">↓</button>';
    return '<div class="card acct' + (a.is_live ? ' live-card' : '') +
      (a.ineligible_reason ? ' bad-card' : '') + (a.disabled ? ' disabled-card' : '') + '">' +
      '<button class="acct-del" title="删除账号（不会退出 agy 当前登录）" data-id="' + esc(a.id) +
        '" data-email="' + esc(a.email) + '" onclick="event.stopPropagation();removeAccount(this)">' +
        ICO.trash + '</button>' +
      '<div class="top" title="' + esc((a.plan || '') + ' · ' + (a.expires_text || '')) + '">' + avatarOf(a) +
        '<div style="min-width:0;flex:1"><div class="email"><span class="em">' + esc(a.email) + '</span>' +
          (tierOf(a) ? '<span class="pbadge">' + tierOf(a) + '</span>' : '') +
          (burnSoon(a) ? '<span class="tag warn" title="按最近几小时的消耗速度估算，重置前会用完">≈' +
            esc(burnSoon(a)) + '</span>' : '') +
          (a.is_live ? '<span class="curpill">当前</span>' : '') +
          (a.agy_eligible === false ? '<span class="tag bad" style="white-space:nowrap" title="' + esc(a.agy_ineligible_reason || a.agy_ineligible_code || '') + '">agy 不可用</span>' : '') +
          '</div>' + orgBadges(a) + acctChips(a) + '</div>' +
      '</div>' + body +
      '<div class="card-foot"><input type="checkbox" class="acctchk" data-id="' + esc(a.id) + '" aria-label="选择账号"' +
        (acctSel.has(a.id) ? ' checked' : '') +
        ' onchange="toggleAcctSel(' + jsArg(a.id) + ', this.checked)" onclick="event.stopPropagation()">' +
        '<span class="when">' + when + '</span>' +
        '<span class="icos">' + icos + '</span></div></div>';
  }).join('');

  // AM 风格：搜索结果上的筛选计数（基于搜索后的全集，选中某筛选时其他计数不跟着变 0）
  const cnt = f => {
    if (f === 'ok') return searchBase.filter(a => !a.ineligible_reason && !a.disabled && !a.requires_reauth && a.agy_eligible !== false).length;
    if (f === 'low') return searchBase.filter(a => ['额度紧张', '部分额度用尽'].includes(statusOf(a).text)).length;
    if (f === 'fail') return searchBase.filter(a => ['额度拉取失败', '额度未知', '已停用'].includes(statusOf(a).text)).length;
    if (f === 'bad') return searchBase.filter(isAbnormal).length;
    if (f.indexOf('tier:') === 0) {
      const tk = f.slice(5);
      return searchBase.filter(a => tierKind(a) === tk).length;
    }
    return searchBase.length;
  };
  const names = { all: '全部', ok: '可用', low: '低配额', bad: '异常' };
  const segChips = ['all', 'ok', 'low', 'bad']
    .filter(f => f === 'all' || cnt(f) > 0 || accountFilter === f)
    .map(f =>
      '<button class="' + (accountFilter === f ? 'on' : '') + '" onclick="accountFilter=\'' + f +
      '\';accountPage=1;renderAccounts()">' + names[f] + '<b>' + cnt(f) + '</b></button>').join('');
  const tierDefs = [['pro', 'Pro'], ['ultra', 'Ultra'], ['enterprise', 'Enterprise'], ['free', 'Free']];
  const visibleTiers = tierDefs.filter(([k]) => cnt('tier:' + k) > 0 || accountFilter === 'tier:' + k);
  const tierChips = visibleTiers.length > 1
    ? visibleTiers.map(([k, label]) =>
        '<button class="' + (accountFilter === 'tier:' + k ? 'on' : '') + '" onclick="accountFilter=\'tier:' + k +
        '\';accountPage=1;renderAccounts()">' + label + '<b>' + cnt('tier:' + k) + '</b></button>').join('')
    : '';
  function accountRow(a) {
    const s = statusOf(a);
    const poolsCompact = poolBars(a, { compact: true });
    const bars = a.ineligible_reason
      ? '<div class="linelig" title="' + esc(a.ineligible_reason) + '">⛔ ' +
        esc(shortInelig(a.ineligible_reason, a.ineligible_code)) + verifyBtn(a) + '</div>' +
        (poolsCompact ? quotaValueLine(a) + poolsCompact : '')
      : quotaValueLine(a) + (poolsCompact || miniWindows(a));
    const when = (a.calls && a.calls.last_text) ? oneLine(a.calls.last_text) : '从未使用';
    return '<tr' + (a.is_live ? ' class="live-row"' : '') + (a.disabled ? ' style="opacity:.55"' : '') + '>' +
      '<td style="width:34px;padding-left:14px"><input type="checkbox" class="acctchk" data-id="' + esc(a.id) + '" aria-label="选择账号"' +
        (acctSel.has(a.id) ? ' checked' : '') +
        ' onchange="toggleAcctSel(' + jsArg(a.id) + ', this.checked)" onclick="event.stopPropagation()"></td>' +
      '<td><div style="display:flex;align-items:center;gap:9px;min-width:0">' +
        avatarOf(a).replace('class="avatar', 'class="avatar sm') +
        '<div style="min-width:0"><div style="font-weight:600;display:flex;align-items:center;gap:6px" ' +
          'title="' + esc((a.plan || '') + ' · ' + (a.expires_text || '')) + '">' +
          esc(a.email) +
          (a.is_live ? '<span class="tag live">当前</span>' : '') +
          (a.ineligible_reason ? '<span class="tag bad">403</span>' : '') +
          (a.agy_eligible === false ? '<span class="tag bad" style="white-space:nowrap" title="' + esc(a.agy_ineligible_reason || a.agy_ineligible_code || '') + '">agy 不可用</span>' : '') +
          (!a.is_live && !a.ineligible_reason ? '<span class="tag ' + s.cls + '">' + s.text + '</span>' : '') +
          (tierOf(a) ? '<span class="pbadge">' + tierOf(a) + '</span>' : '') +
        '</div>' + orgBadges(a) + acctChips(a) + '</div></div></td>' +
      '<td style="width:40%">' + bars + '</td>' +
      '<td class="muted" style="font-size:11px;line-height:1.45;white-space:nowrap">' + when + '</td>' +
      '<td><div class="icos">' +
        '<button class="icobtn" title="账号详情" data-id="' + esc(a.id) + '" onclick="showDetail(this.dataset.id)">' + ICO.info + '</button>' +
        '<button class="icobtn" title="刷新此账号额度" data-id="' + esc(a.id) + '" onclick="refreshOne(this.dataset.id, this)">' + ICO.retry + '</button>' +
        '<button class="icobtn" title="' + (a.disabled ? '启用此账号' : '停用此账号') + '" data-id="' + esc(a.id) + '" data-off="' + (a.disabled ? '0' : '1') + '" onclick="toggleDisabledRow(this.dataset.id, this.dataset.off === \'1\', this)">' + (a.disabled ? ICO.play : ICO.pause) + '</button>' +
        (a.is_live ? '<button class="icobtn switchbtn" disabled title="当前使用中">当前</button>'
          : '<button class="icobtn switchbtn" title="切换到此账号" data-id="' + esc(a.id) + '" onclick="switchTo(this.dataset.id, this)">切换</button>') +
        '<button class="icobtn" title="复制切号命令" data-email="' + esc(a.email) + '" onclick="copySwitchCmd(this.dataset.email)">' + ICO.copy + '</button>' +
        '<button class="icobtn"' + (manualOrderDisabled ? ' disabled' : '') + ' title="' + esc(manualOrderDisabled ? L('默认顺序下可调整', 'Available in default order') : '上移') + '" onclick="moveAccount(' + jsArg(a.id) + ', -1)">↑</button>' +
        '<button class="icobtn"' + (manualOrderDisabled ? ' disabled' : '') + ' title="' + esc(manualOrderDisabled ? L('默认顺序下可调整', 'Available in default order') : '下移') + '" onclick="moveAccount(' + jsArg(a.id) + ', 1)">↓</button>' +
        '<button class="icobtn danger" title="删除账号" data-id="' + esc(a.id) + '" data-email="' + esc(a.email) + '" onclick="removeAccount(this)">' + ICO.trash + '</button>' +
      '</div></td></tr>';
  }
  const emptyHTML = (st.accounts || []).length
    ? '<div class="card empty">没有符合条件的账号 <button onclick="accountFilter=\'all\';renderAccounts()">清除筛选</button></div>'
    : '<div class="card empty">暂无账号，先添加账号 <button class="primary" onclick="addAccount()">＋ 添加账号</button></div>';
  const sortTh = (mode, zhLabel) => {
    const active = accountSort === mode;
    const arrow = active ? (accountSortAsc ? '↑' : '↓') : '';
    return '<button type="button" class="th-sort' + (active ? ' on' : '') + '" onclick="setAccountSort(\'' + mode + '\', true)">' +
      '<span>' + zhLabel + '</span>' + (arrow ? '<span class="sort-ind">' + arrow + '</span>' : '') + '</button>';
  };
  const listTable = pageAccs.length ?
    '<div class="card" style="padding:4px 0 0"><div class="table-wrap"><table><thead><tr>' +
    '<th style="width:34px;padding-left:14px"><input type="checkbox" class="acctchk" aria-label="全选账号" ' +
      (pageAccs.length && pageAccs.every(a => acctSel.has(a.id)) ? 'checked' : '') +
      ' onchange="selectAllAccts(this.checked)"></th><th>' + sortTh('email', '邮箱') + '</th>' +
    '<th style="width:40%">' + sortTh('overall', '5H / 周配额') + '</th><th>' + sortTh('recent', '最后使用') + '</th><th style="width:120px">操作</th></tr></thead><tbody>' +
    pageAccs.map(accountRow).join('') + '</tbody></table></div></div>'
    : emptyHTML;
  const sortItems = [
    ['default', '默认顺序', 'Default order'],
    ['overall', '按综合余量', 'By overall quota'],
    ['gemini', '按 Gemini 5H', 'By Gemini 5H'],
    ['claude', '按 Claude 5H', 'By Claude 5H'],
    ['recent', '按最近使用', 'By recent usage'],
    ['email', '按邮箱 A–Z', 'By email A–Z']
  ].map(([m, zh, en]) => {
    const lbl = esc(L(zh, en));
    return '<button class="' + (accountSort === m ? 'on' : '') +
      '" onclick="this.closest(\'details\').open=false;setAccountSort(\'' + m + '\')">' +
      (accountSort === m ? '✓ ' : '') + lbl + '</button>';
  }).join('');
  const shownFrom = totalFiltered ? (startIdx + 1) : 0;
  const shownTo = endIdx;
  const footText = totalFiltered === 0
    ? L('显示 0 条，共 ' + totalAll + ' 条', 'Showing 0 of ' + totalAll)
    : L(
        '显示第 ' + shownFrom + ' 到 ' + shownTo + ' 条，共 ' + totalFiltered + ' 条' +
          (totalFiltered !== totalAll ? '（总计 ' + totalAll + ' 条）' : '') +
          (accountFilter !== 'all' ? '（已筛选）' : ''),
        'Showing ' + shownFrom + '–' + shownTo + ' of ' + totalFiltered +
          (totalFiltered !== totalAll ? ' (' + totalAll + ' total)' : '') +
          (accountFilter !== 'all' ? ' (filtered)' : '')
      );
  const prevLbl = esc(L('上一页', 'Prev'));
  const nextLbl = esc(L('下一页', 'Next'));
  const pageInfoLbl = esc(L('第 ' + accountPage + ' / ' + totalPages + ' 页', 'Page ' + accountPage + ' / ' + totalPages));
  const toggleAllLbl = esc(accountShowAll ? L('分页显示', 'Paginate') : L('全部显示', 'Show all'));
  const pagerHtml = totalFiltered > pageSize
    ? '<div class="listfoot-pager">' +
        (!accountShowAll
          ? '<button type="button" class="btn" ' + (accountPage <= 1 ? 'disabled ' : '') +
              'onclick="setAccountPage(' + (accountPage - 1) + ')">' + prevLbl + '</button>' +
            '<span class="pager-info">' + pageInfoLbl + '</span>' +
            '<button type="button" class="btn" ' + (accountPage >= totalPages ? 'disabled ' : '') +
              'onclick="setAccountPage(' + (accountPage + 1) + ')">' + nextLbl + '</button>'
          : '') +
        '<button type="button" class="btn" onclick="toggleAccountShowAll()">' + toggleAllLbl + '</button>' +
      '</div>'
    : '';
  $('#page-accounts').innerHTML =
    '<div class="toolbar">' +
      '<div class="vtoggle">' +
        '<button class="' + (accountView === 'list' ? 'on' : '') + '" onclick="setView(\'list\')">列表</button>' +
        '<button class="' + (accountView === 'grid' ? 'on' : '') + '" onclick="setView(\'grid\')">卡片</button>' +
      '</div>' +
      '<div class="seg">' + segChips + '</div>' +
      (tierChips ? '<div class="seg" title="按订阅档位筛选">' + tierChips + '</div>' : '') +
      '<div style="flex:1"></div>' +
      (acctSel.size ? '<div class="selbar"><b>已选 ' + acctSel.size + '</b>' +
        '<button onclick="refreshSelectedQuotas(this)">刷新所选</button>' +
        '<button onclick="batchExportAccts()">导出所选</button>' +
        '<button class="danger" onclick="batchDeleteAccts(this)">删除所选</button>' +
        '<button onclick="acctSel.clear();renderAccounts()">取消</button></div>' : '') +
      ((STATE.data && STATE.data.recommend && STATE.data.recommend.overall)
        ? '<button onclick="useBestAccount(this)" title="按当前额度挑余量最高的可用账号并切换">智能选号</button>' : '') +
      '<button onclick="refreshQuota(this)">刷新所有</button>' +
      '<button class="primary" onclick="addAccount()">＋ 添加账号</button>' +
      '<details class="tb-more"><summary title="更多操作">⋯</summary><div class="tb-menu">' +
        sortItems +
        '<div class="tb-sep"></div>' +
        '<button onclick="this.closest(\'details\').open=false;exportAccounts()">导出账号…</button>' +
        '<button onclick="this.closest(\'details\').open=false;checkEligibility(this)">检测资格</button>' +
      '</div></details>' +
    '</div>' +
    (accountView === 'list' ? listTable :
      '<div class="grid acct-grid">' + (cards || emptyHTML) + '</div>') +
    '<div class="listfoot muted listfoot-row"><span>' + esc(footText) + '</span>' + pagerHtml + '</div>';
}

function openMiniWindow() {
  try {
    const w = window.open(location.origin + '/?mini=1#/mini', 'agy-switch-mini', 'popup=yes,width=380,height=540,resizable=yes');
    if (w && !w.closed) {
      if (w.focus) w.focus();
      return;
    }
  } catch (e) {}
  location.hash = '#/mini';
}

function exitMiniMode() {
  if (location.search.indexOf('mini=1') >= 0 && window.history && history.replaceState) {
    history.replaceState(null, '', '/#/dashboard');
    loadPage('dashboard');
    return;
  }
  location.hash = '#/dashboard';
}

function renderMini() {
  const st = STATE.data;
  const root = $('#page-mini');
  if (!st || !root) return;
  const all = (st.accounts || []).slice();
  const cur = all.find(a => a.active || (st.active_id && a.id === st.active_id)) || null;
  const others = sortAccountsList(all.filter(a => !cur || a.id !== cur.id), 'overall', false);
  const ordered = cur ? [cur].concat(others) : others;
  const pColor = p => p >= 50 ? 'var(--green,#22c55e)' : (p >= 20 ? 'var(--amber,#f59e0b)' : 'var(--red,#ef4444)');
  const miniBar = (label, pct) => {
    const valid = pct >= 0;
    const show = valid ? Math.max(0, Math.min(100, Math.round(pct))) : 0;
    return '<div class="mini-bar-item">' +
      '<div class="mini-bar-hd"><span>' + label + '</span><span>' + (valid ? show + '%' : '—') + '</span></div>' +
      '<div class="mini-bar-track"><div class="mini-bar-fill" style="width:' + show + '%;background:' + pColor(valid ? show : 0) + '"></div></div>' +
    '</div>';
  };
  const curTier = cur ? (typeof tierOf === 'function' ? tierOf(cur) : (cur.tier || '')) : '';
  const bestLbl = esc(L('切到最优', 'Use best'));
  const restartLbl = esc(L('重开 IDE / 会话', 'Restart'));
  const emptyCurMsg = esc(L('暂无激活账号，请先在完整页面添加。', 'No active account yet. Add one in full view.'));
  const curBox = cur
    ? '<div class="mini-cur">' +
        '<div class="mini-cur-top">' +
          '<span class="mini-email" title="' + esc(cur.email || cur.id) + '">' + esc(cur.email || cur.id) + '</span>' +
          (curTier ? '<span class="pbadge">' + esc(String(curTier).toUpperCase()) + '</span>' : '') +
        '</div>' +
        '<div class="mini-bars">' +
          miniBar('Gemini 5H', fam5hRemaining(cur, 'gemini')) +
          miniBar('Claude 5H', fam5hRemaining(cur, 'claude')) +
        '</div>' +
        '<div class="mini-cur-btns">' +
          '<button type="button" class="btn pri" onclick="useBestAccount(this)">' + bestLbl + '</button>' +
          '<button type="button" class="btn" onclick="openRestartPicker(this)">' + restartLbl + '</button>' +
        '</div>' +
      '</div>'
    : '<div class="mini-cur"><div class="muted">' + emptyCurMsg + '</div></div>';
  const alertLbl = esc(L('异常', 'Alert'));
  const activeLbl = esc(L('当前', 'Active'));
  const switchLbl = esc(L('切换', 'Switch'));
  const refreshTitle = esc(L('刷新配额', 'Refresh quota'));
  const refreshLbl = esc(L('刷新', 'Refresh'));
  const fullViewLbl = esc(L('完整界面', 'Full view'));
  const noAcctLbl = esc(L('暂无账号', 'No accounts'));
  const rows = ordered.map(a => {
    const isCur = !!(cur && a.id === cur.id);
    const bad = !!(a.disabled || (typeof isAbnormal === 'function' && isAbnormal(a)));
    const tier = typeof tierOf === 'function' ? tierOf(a) : (a.tier || '');
    const g = fam5hRemaining(a, 'gemini');
    const c = fam5hRemaining(a, 'claude');
    const fmtQ = (k, p) => '<span class="mini-qpill">' + k + ' ' + (p >= 0 ? Math.round(p) + '%' : '—') + '</span>';
    return '<div class="mini-row' + (isCur ? ' cur' : '') + (bad ? ' bad' : '') + '">' +
      '<div class="mini-row-l">' +
        '<div class="mini-row-name">' +
          '<span class="mini-email" title="' + esc(a.email || a.id) + '">' + esc(a.email || a.id) + '</span>' +
          (tier ? '<span class="pbadge">' + esc(String(tier).toUpperCase()) + '</span>' : '') +
        '</div>' +
        '<div class="mini-row-meta">' +
          fmtQ('G 5H', g) + fmtQ('C 5H', c) +
          (bad ? '<span class="achip">' + alertLbl + '</span>' : '') +
        '</div>' +
      '</div>' +
      '<div class="mini-row-r">' +
        (isCur
          ? '<span class="achip">' + activeLbl + '</span>'
          : '<button type="button" class="btn sm" onclick="switchTo(' + jsArg(a.id) + ',this)">' + switchLbl + '</button>') +
      '</div>' +
    '</div>';
  }).join('');
  root.innerHTML =
    '<div class="mini-shell">' +
      '<div class="mini-head">' +
        '<div class="mini-brand"><span>agy-switch</span><span class="pbadge">MINI</span></div>' +
        '<div class="mini-acts">' +
          '<button type="button" class="btn sm" title="' + refreshTitle + '" onclick="refreshQuota(this)">' + refreshLbl + '</button>' +
          '<button type="button" class="btn sm" onclick="exitMiniMode()">' + fullViewLbl + '</button>' +
        '</div>' +
      '</div>' +
      curBox +
      '<div class="mini-list">' + (rows || '<div class="muted">' + noAcctLbl + '</div>') + '</div>' +
    '</div>';
}

async function showDetail(id) {
  const st = STATE.data;
  const a = (st.accounts || []).find(x => x.id === id);
  if (!a) return;
  const s = statusOf(a);
  showModal('<h3 style="display:flex;align-items:center;gap:10px">' + avatarOf(a) + '<span style="word-break:break-all">' +
    esc(a.email) + '</span><span class="tag ' + s.cls + '">' + s.text + '</span>' +
    '<button class="close" style="margin-left:auto" onclick="closeModal()">关闭</button></h3>' +
    '<div class="kv">' +
    '<span>账号 ID</span><span class="mono">' + esc(a.id) + '</span>' +
    '<span>套餐</span><span>' + esc(a.plan || '未知') + '</span>' +
    '<span>agy 资格</span><span' + (a.agy_eligible === false ? ' title="' + esc(a.agy_ineligible_reason || '') + '"' : '') + '>' +
      (a.agy_eligible === false
        ? '<b style="color:#fb7185">不可用（agy 会拒绝）</b> ' + esc(shortAgyReason(a))
        : (a.agy_eligible === true ? '✓ 可调度' : '未检测（刷新额度后更新）')) + '</span>' +
    '<span>凭据到期</span><span>' + esc(a.expires_text) + (a.expires_at ? '（' + new Date(a.expires_at * 1000).toLocaleString() + '）' : '') + '</span>' +
    '<span>access token</span><span><span class="mono" id="tokView">' + esc(a.token_hint || '—') + '</span> ' +
      '<button style="padding:2px 8px;font-size:11px" onclick="revealToken(' + jsArg(a.id) + ')">显示完整</button> ' +
      '<button style="padding:2px 8px;font-size:11px" onclick="copyToken(' + jsArg(a.id) + ')">复制</button></span>' +
    '<span>refresh token</span><span>' + (a.has_refresh_token ? '已保存' : '无') + '</span>' +
    '<span>最近调用</span><span>' + esc(a.calls ? a.calls.last_text : '无') + '</span>' +
    '</div>' +
    (a.ineligible_reason ? '<div class="notice" style="border-color:#5b2525;color:var(--red)">' +
        '<b>不可用原因</b>（' + esc(a.ineligible_code || '未知') + '）<br>' +
        esc(shortInelig(a.ineligible_reason, a.ineligible_code)) + verifyBtn(a) + '</div>' : '') +
    ((a.quota || {}).error ? '<div class="notice" style="border-color:#5b4a1d;color:var(--amber)">额度拉取失败：' + esc((a.quota || {}).error) + '</div>' : '') +
    '<h2 style="margin-top:16px">时间线</h2>' +
    '<div class="kv">' +
    '<span>创建时间</span><span>' + fmtWhen(a.created_at) + '</span>' +
    '<span>授权时间</span><span>' + fmtWhen(a.authenticated_at) + '</span>' +
    '<span>上次切换</span><span>' + fmtWhen(a.last_switched_at) + '</span>' +
    '<span>上次刷新额度</span><span>' + fmtWhen(a.last_refreshed_at) + '</span>' +

    '</div>' +
    ((a.switch_meta && (a.switch_meta.files || a.switch_meta.killed))
      ? '<h2 style="margin-top:16px">上次切换记录</h2><div class="kv">' +
        '<span>同步文件数</span><span>' + (a.switch_meta.files || 0) + '</span>' +
        '<span>结束旧进程</span><span>' + (a.switch_meta.killed ? '是' : '否') + '</span>' +
        '<span>重启会话</span><span>' + (a.switch_meta.restarted && a.switch_meta.restarted.total
            ? '是（' + a.switch_meta.restarted.total + ' 个 pane）' : '否') + '</span>' +
        '<span>凭据核对</span><span>' + (a.switch_meta.verified ? '✓ 一致' : '未核对') + '</span></div>' : '') +
    '<h2 style="margin-top:16px">配额详情</h2>' +
    '<div class="kv" style="margin-bottom:6px">' +
      '<span>GCP Project ID</span><span class="mono">' + esc(a.project_id || '—') + '</span>' +
    '</div>' +
    (a.weekly_value ?
      '<div class="kv" style="margin-bottom:6px"><span>本周剩余额度 ≈</span><span>$' +
      Number(a.weekly_value.weekly_value_usd).toFixed(2) + ' / ¥' +
      Number(a.weekly_value.weekly_value_cny || 0).toFixed(2) + ' / ≈' +
      fmtTokens(a.weekly_value.token_equivalent) + ' tok' +
      ' <span class="qnote" style="display:inline">（按订阅价折算，非官方计价 · 价格表 ' +
      esc(a.weekly_value.price_version || '') + '）</span></span></div>' : '') +
    '<div class="prio">' +
      '<label>默认<input id="pDef" type="number" min="1" max="100" value="' + (a.priority || 50) + '"></label>' +
      '<label>Gemini<input id="pGem" type="number" min="1" max="100" placeholder="跟随默认" value="' + esc(a.priority_gemini) + '"></label>' +
      '<label>Claude<input id="pCla" type="number" min="1" max="100" placeholder="跟随默认" value="' + esc(a.priority_claude) + '"></label>' +
      '<button onclick="savePriority(' + jsArg(a.id) + ')">保存优先级</button>' +
    '</div>' +
    '<div class="qnote">1–100，数字越小越优先：余量相差不到 10 个百分点时按优先级决胜。族级留空则跟随默认。</div>' +
    ((a.quota_flat || []).length ? (a.quota_flat || []).map(b =>
      '<div class="qrow"><div class="qhead"><span class="name">' + esc(b.label) +
      '</span><span class="val">' + pct1(b.remaining) + (b.reset ? ' · ' + resetText(b.reset) : '') + '</span></div>' +
      barHTML(b.remaining) + '</div>').join('')
      : '<div class="empty">还没有额度数据，点「刷新额度」拉取</div>') +
    ((a.models_flat || []).length
      ? '<h2 style="margin-top:16px">模型级额度 <span class="sub">' + (a.models_flat || []).length + ' 个有权限</span></h2>' +
        '<div class="mgrid mscroll">' + (a.models_flat || []).map(m =>
          '<div class="mrow" title="' + esc(m.id || '') + '"><span class="mn">' + esc(m.label) + '</span>' +
          '<span class="mv ' + quotaColor(Math.round((m.remaining || 0) * 100)) + '">' + Math.round((m.remaining || 0) * 100) + '%</span>' +
          '<span class="mr" title="' + esc(m.reset ? new Date(Date.parse(m.reset)).toLocaleString() : '') + '">' +
            (m.reset ? resetCompact(m.reset) : '—') + '</span></div>').join('') +
        '</div>' : '') +
    '<h2 style="margin-top:16px">备注与停用</h2>' +
    '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' +
      '<input id="labelInput" value="' + esc(a.label || '') + '" placeholder="自定义备注（如：工作号/备用）" ' +
        'style="flex:1;min-width:180px;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:#0d1119;color:var(--text)">' +
      '<button onclick="saveLabel(' + jsArg(a.id) + ')">保存备注</button>' +
      '<button class="' + (a.disabled ? '' : 'warn') + '" onclick="toggleDisabled(' + jsArg(a.id) + ', ' + (a.disabled ? 'false' : 'true') + ', this)">' +
        (a.disabled ? '取消停用' : '停用账号') + '</button>' +
    '</div>' +
    '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px">' +
      '<input id="groupInput" value="' + esc(a.group || '') + '" placeholder="分组（如：工作 / 备用）" ' +
        'style="width:160px;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:#0d1119;color:var(--text)">' +
      '<input id="tagsInput" value="' + esc((a.tags || []).join(', ')) + '" placeholder="标签，逗号分隔" ' +
        'style="flex:1;min-width:180px;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:#0d1119;color:var(--text)">' +
      '<button onclick="saveOrganization(' + jsArg(a.id) + ')">保存分组/标签</button>' +
    '</div>' +
    '<div class="notice">停用的账号不再参与「最佳账号推荐」；切换仍可用（手动指定）。</div>' +
    '<div style="margin-top:16px;display:flex;gap:8px;flex-wrap:wrap">' +
      (a.is_live ? '' : '<button class="primary" onclick="closeModal();switchTo(' + jsArg(a.id) + ', null, true)">切换并续接</button>') +
      ((a.is_live || !st.running_count) ? '' : '<button class="warn" title="会结束正在跑的 agy 会话：当前回合中断，随后在新账号下续接同一段对话" onclick="closeModal();switchTo(' + jsArg(a.id) + ', null, false, true)">切换并原地续接</button>') +
      (a.is_live ? '' : '<button onclick="closeModal();switchTo(' + jsArg(a.id) + ')">仅切换</button>') +
      '<button onclick="openTerminal(\'\', this)">开新会话(本账号)</button>' +
      '<button onclick="copyCmd(' + jsArg('agy-switch use ' + shQuote(a.email) + ' -c') + ')">复制「切换并续接」命令</button>' +
      '<button onclick="closeModal();addAccount()">重新授权登录</button>' +
    '</div>');
}
function fallbackCopy(text) {
  const ta = document.createElement('textarea');
  ta.value = text;
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand('copy'); toast('已复制：' + text); }
  catch (e) { toast('复制失败，请手动复制：' + text, true); }
  document.body.removeChild(ta);
}
function copyCmd(text) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(() => toast('已复制：' + text), () => fallbackCopy(text));
  } else { fallbackCopy(text); }
}
async function showConversations() {
  try {
    const r = await api('/api/conversations?limit=30');
    const rows = (r.conversations || []).map(c =>
      '<tr><td class="mono">' + esc(c.short) + '</td><td data-no-i18n>' + esc(c.title || '') + '</td><td>' + c.steps +
      '</td><td>' + esc(c.modified_text) + '</td><td><button onclick="openConversation(' + jsArg(c.id) + ')">阅读</button> ' +
      '<button onclick="openTerminal(' + jsArg(c.id) + ')">开新会话</button> ' +
      '<button onclick="copyCmd(' + jsArg('agy --conversation ' + shQuote(c.id)) + ')">复制命令</button></td></tr>').join('');
    $('#modal-root').innerHTML = '<div class="overlay" onclick="if(event.target===this)closeModal()">' +
      '<div class="modal" role="dialog" aria-modal="true"><button class="close" onclick="closeModal()">✕</button>' +
      '<h3>agy 本地对话（' + (r.conversations || []).length + '）</h3>' +
      '<div class="notice" style="margin-top:0">历史保存在 <span class="mono">conversations/&lt;ID&gt;.db</span>，与账号无关；' +
      '切到新账号后运行复制的命令即可继续该对话（最近一次也可用 <span class="mono">agy -c</span>）。</div>' +
      '<table><thead><tr><th>ID</th><th>标题</th><th>步数</th><th>最后活跃</th><th></th></tr></thead><tbody>' + rows + '</tbody></table>' +
      '</div></div>';
  } catch (e) { toast('读取对话失败：' + e.message, true); }
}
let CONV_STATE = null;

async function openConversation(id, before) {
  try {
    const q = '/api/conversation?id=' + encodeURIComponent(id) + (before ? '&before=' + before : '') + '&limit=120';
    const r = await api(q);
    if (!r.ok) { toast(r.error || '读取失败', true); return; }
    if (!CONV_STATE || CONV_STATE.id !== id) {
      CONV_STATE = { id: id, messages: [] };
    }
    CONV_STATE.meta = r;
    CONV_STATE.title = r.title || '(无标题)';
    CONV_STATE.has_more = !!r.has_more;
    CONV_STATE.next_before = r.next_before || 0;
    CONV_STATE.messages = before ? (r.messages || []).concat(CONV_STATE.messages) : (r.messages || []);
    renderConversation(!!before);
  } catch (e) {
    toast('读取对话失败：' + e.message, true);
  }
}

function convRoleLabel(role) {
  return { user: '你', assistant: 'agy', tool: '工具结果', error: '错误' }[role] || role || '?';
}

function renderConversation(keepScroll) {
  const c = CONV_STATE;
  if (!c) return;
  const m = c.meta || {};
  const prevBody = keepScroll ? $('#convBody') : null;
  const prevH = prevBody ? prevBody.scrollHeight : 0;
  const prevT = prevBody ? prevBody.scrollTop : 0;
  const rows = (c.messages || []).map(msg => {
    const role = msg.role || 'assistant';
    const tool = msg.tool ? '<span class="chip">' + esc(msg.tool) + '</span>' : '';
    let when = '';
    if (msg.ts) {
      try { when = new Date(msg.ts * 1000).toLocaleTimeString('zh-CN', { hour12: false }); } catch (e) {}
    }
    const search = (((msg.text || '') + ' ' + (msg.tool || '') + ' ' + (msg.command || '')).toLowerCase());
    return '<div class="conv-msg ' + esc(role) + '" data-text="' + esc(search) + '">' +
      '<div class="mh"><b>' + convRoleLabel(role) + '</b>' + tool +
      (when ? '<span>' + when + '</span>' : '') + '<span>#' + msg.idx + '</span></div>' +
      (msg.text ? '<div class="mt">' + esc(msg.text) + '</div>' : '') +
      (msg.command ? '<div class="mc">' + esc(msg.command) + '</div>' : '') +
      '</div>';
  }).join('');
  const head = '<div class="conv-head"><div style="min-width:0">' +
    '<div class="t" data-no-i18n>' + esc(c.title) + '</div>' +
    '<div class="d">' + esc(String(m.id || '').slice(0, 8)) + ' · ' +
      (UI_LANG === 'en'
        ? ((m.steps_total || 0) + ' steps · showing ' + (c.messages || []).length)
        : ((m.steps_total || 0) + ' 步 · 当前显示 ' + (c.messages || []).length + ' 条')) +
      ' · ' + esc(m.modified_text || '') +
      (m.workspace ? ' · <span data-no-i18n>' + esc(m.workspace) + '</span>' : '') + '</div></div>' +
    '<div class="conv-tools">' +
      '<button class="am-btn-ghost" onclick="openTerminal(' + jsArg(m.id || '') + ', this)">开新会话</button>' +
      '<button class="am-btn-ghost" onclick="copyCmd(' + jsArg('agy --conversation ' + shQuote(m.id || '')) + ')">复制续接命令</button>' +
      '<button class="am-btn-ghost" onclick="closeConv()">关闭</button>' +
    '</div></div>' +
    '<div class="conv-search"><input id="convFilter" placeholder="过滤消息内容…" oninput="filterConv()"></div>';
  const more = (c.has_more && c.next_before)
    ? '<div style="text-align:center;margin:2px 0 10px"><button class="am-btn-ghost" onclick="loadOlderConv(this)">加载更早的消息</button></div>'
    : '';
  $('#modal-root').innerHTML = '<div class="overlay" onclick="if(event.target===this)closeConv()">' +
    '<div class="modal conv" role="dialog" aria-modal="true">' + head +
    '<div class="conv-body" id="convBody">' + more +
    (rows || '<div class="empty">这个会话还没有可显示的文本消息</div>') + '</div></div></div>';
  const body = $('#convBody');
  if (body) {
    if (keepScroll) body.scrollTop = body.scrollHeight - prevH + prevT;
    else body.scrollTop = 0;
  }
}

function filterConv() {
  const box = $('#convFilter');
  const q = ((box && box.value) || '').trim().toLowerCase();
  document.querySelectorAll('#convBody .conv-msg').forEach(el => {
    el.style.display = (!q || (el.dataset.text || '').includes(q)) ? '' : 'none';
  });
}

async function loadOlderConv(btn) {
  if (!CONV_STATE || !CONV_STATE.has_more || !CONV_STATE.next_before) return;
  if (btn) { btn.disabled = true; btn.textContent = '加载中…'; }
  await openConversation(CONV_STATE.id, CONV_STATE.next_before);
}

function closeConv() { CONV_STATE = null; closeModal(); }

async function openTerminal(conv, btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/terminal/open', conv ? { conversation: conv } : {});
    if (r.ok) toast('已开新终端会话' + (r.command ? '：' + r.command : ''));
    else { if (r.fallback) copyCmd(r.fallback); toast('开终端失败：' + (r.error || '未知'), true); }
  } catch (e) {
    copyCmd('agy -c');
    toast('开终端失败：' + e.message + '，已复制命令', true);
  }
  if (btn) btn.disabled = false;
}
async function restartDaemon(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/agy/daemon/restart', {});
    if (r.skipped) toast(r.reason || '守护进程未运行，无需重启');
    else toast(r.ok ? '守护进程已重启' : '重启完成，但状态未确认', !r.ok);
    await refreshState();
  } catch (e) { toast('重启守护进程失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
async function revealToken(id) {
  try {
    const r = await api('/api/account/token?id=' + encodeURIComponent(id));
    const el = $('#tokView');
    if (el) el.textContent = r.access_token || '—';
    if (r.access_token) toast('已显示 access token（仅本机可见）');
  } catch (e) { toast('读取失败：' + e.message, true); }
}
async function copyToken(id) {
  try {
    const r = await api('/api/account/token?id=' + encodeURIComponent(id));
    if (!r.access_token) return toast('没有 access token', true);
    await navigator.clipboard.writeText(r.access_token);
    toast('access token 已复制');
  } catch (e) { toast('复制失败：' + e.message, true); }
}
async function saveLabel(id) {
  const el = document.getElementById('labelInput');
  if (!el) return;
  try {
    const r = await postJSON('/api/account/update', { id: id, label: el.value });
    toast('备注已保存：' + (r.label || '（空）'));
    await refreshState();
  } catch (e) { toast('保存失败：' + e.message, true); }
}
async function saveOrganization(id) {
  const group = ($('#groupInput') || {}).value || '';
  const tags = (($('#tagsInput') || {}).value || '').split(',').map(x => x.trim()).filter(Boolean);
  try {
    await postJSON('/api/account/update', { id, group, tags });
    toast('分组/标签已保存');
    await refreshState();
    showDetail(id);
  } catch (e) { toast('保存失败：' + e.message, true); }
}
async function savePriority(id) {
  const pick = (sel) => { const el = $(sel); const v = el ? el.value.trim() : ''; return v === '' ? null : Number(v); };
  const body = { id: id, priority: pick('#pDef'), priority_gemini: pick('#pGem'), priority_claude: pick('#pCla') };
  for (const k of ['priority', 'priority_gemini', 'priority_claude']) {
    const v = body[k];
    if (v !== null && (!Number.isInteger(v) || v < 1 || v > 100)) { toast('优先级必须是 1–100 的整数', true); return; }
  }
  try {
    const r = await postJSON('/api/account/update', body);
    toast('优先级已保存（默认 ' + r.priority + '）');
    await refreshState();
  } catch (e) { toast('保存失败：' + e.message, true); }
}
async function toggleDisabled(id, value, btn) {
  try {
    await postJSON('/api/account/update', { id: id, disabled: value });
    toast(value ? '已停用（不再参与推荐）' : '已恢复');
    await refreshState();
    showDetail(id);
  } catch (e) { toast('操作失败：' + e.message, true); if (btn) btn.disabled = false; }
}
let acctSel = new Set();
function toggleAcctSel(id, on) {
  if (on) acctSel.add(id); else acctSel.delete(id);
  renderAccounts();
}
function selectAllAccts(on) {
  const ids = $$('#page-accounts .acctchk').map(el => el.dataset.id).filter(Boolean);
  acctSel = new Set(on ? ids : []);
  renderAccounts();
}
async function moveAccount(id, delta) {
  const visible = $$('#page-accounts .acctchk').map(el => el.dataset.id).filter(Boolean);
  const index = visible.indexOf(id);
  const target = visible[index + delta];
  if (index < 0 || !target) return;
  const order = (STATE.data.accounts || []).map(a => a.id);
  const from = order.indexOf(id), to = order.indexOf(target);
  if (from < 0 || to < 0) return;
  [order[from], order[to]] = [order[to], order[from]];
  try {
    await postJSON('/api/account/order', { order });
    await refreshState();
  } catch (e) { toast('排序失败：' + e.message, true); }
}
async function refreshSelectedQuotas(btn) {
  const ids = Array.from(acctSel);
  if (!ids.length) return;
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '刷新中…'; }
  try {
    const r = await postJSON('/api/quota/refresh', { ids });
    toast('已刷新 ' + (r.count || ids.length) + ' 个账号');
    await refreshState();
  } catch (e) { toast('刷新失败：' + e.message, true); }
  if (btn) { btn.disabled = false; btn.textContent = old; }
}
let CONFIRM_POP = null;
let CONFIRM_CLEANUP = null;
function closeConfirmPop() {
  if (CONFIRM_POP) { CONFIRM_POP.remove(); CONFIRM_POP = null; }
  if (CONFIRM_CLEANUP) { CONFIRM_CLEANUP(); CONFIRM_CLEANUP = null; }
}
function confirmAction(anchor, opts) {
  // 贴着触发按钮的二次确认；不挡整页、不打断当前操作。Esc/点空白取消，默认聚焦「取消」
  closeConfirmPop();
  opts = opts || {};
  const pop = document.createElement('div');
  pop.className = 'confirm-pop';
  pop.setAttribute('role', 'dialog');
  pop.innerHTML = '<div class="cp-h"></div>' +
    '<div class="cp-b">' + (opts.html || '') + '</div>' +
    '<div class="cp-acts"><button type="button" class="cp-cancel"></button>' +
    '<button type="button" class="cp-ok"></button></div>';
  pop.querySelector('.cp-h').textContent = opts.title || '';
  pop.querySelector('.cp-cancel').textContent = opts.cancelText || L('取消', 'Cancel');
  pop.querySelector('.cp-ok').textContent = opts.confirmText || L('确定', 'Confirm');
  document.body.appendChild(pop);
  const place = function () {
    if (!anchor || !anchor.isConnected) { closeConfirmPop(); return; }
    const r = anchor.getBoundingClientRect();
    const w = pop.offsetWidth, h = pop.offsetHeight, pad = 10;
    let left = r.right - w;
    let top = r.bottom + 8;
    const above = top + h > window.innerHeight - pad;
    if (above) top = r.top - h - 8;
    pop.classList.toggle('above', above);
    left = Math.max(pad, Math.min(left, window.innerWidth - w - pad));
    top = Math.max(pad, Math.min(top, window.innerHeight - h - pad));
    pop.style.left = left + 'px';
    pop.style.top = top + 'px';
  };
  place();
  CONFIRM_POP = pop;
  const finish = function (ok) {
    closeConfirmPop();
    if (ok) { if (opts.onConfirm) opts.onConfirm(); }
    else if (opts.onCancel) opts.onCancel();
  };
  pop.querySelector('.cp-cancel').onclick = function (e) { e.stopPropagation(); finish(false); };
  pop.querySelector('.cp-ok').onclick = function (e) { e.stopPropagation(); finish(true); };
  const onDown = function (e) { if (!pop.contains(e.target)) finish(false); };
  const onKey = function (e) { if (e.key === 'Escape') { e.stopPropagation(); finish(false); } };
  const onReflow = function () { place(); };
  setTimeout(function () { document.addEventListener('mousedown', onDown, true); }, 0);
  document.addEventListener('keydown', onKey);
  window.addEventListener('scroll', onReflow, true);
  window.addEventListener('resize', onReflow);
  CONFIRM_CLEANUP = function () {
    document.removeEventListener('mousedown', onDown, true);
    document.removeEventListener('keydown', onKey);
    window.removeEventListener('scroll', onReflow, true);
    window.removeEventListener('resize', onReflow);
  };
  pop.querySelector('.cp-cancel').focus();
}
async function batchDeleteAccts(btn) {
  const ids = Array.from(acctSel);
  if (!ids.length) return;
  confirmAction(btn, {
    title: L('删除所选账号', 'Delete selected accounts'),
    html: L('把选中的 ', 'Remove the ') + '<b>' + ids.length + '</b>' +
      L(' 个账号从账号库删除？<br>不会退出 agy 当前登录。',
        ' selected account(s) from the library?<br>This does not sign out agy.'),
    confirmText: L('删除', 'Delete'),
    onConfirm: async function () {
      let ok = 0;
      for (const id of ids) {
        try { await postJSON('/api/remove', { id }); ok++; } catch (e) {}
      }
      acctSel.clear();
      toast(L('已删除 ', 'Deleted ') + ok + L(' 个账号', ' account(s)'));
      await refreshState();
    },
  });
}
async function batchExportAccts() {
  const ids = new Set(Array.from(acctSel));
  if (!ids.size) return;
  if (!confirm('导出所选账号？\n导出文件包含登录凭据，等同账号密码，请妥善保管。')) return;
  const emails = new Set(((STATE.data && STATE.data.accounts) || []).filter(a => ids.has(a.id)).map(a => a.email));
  const r = await api('/api/export?creds=1');
  const picked = (r.accounts || []).filter(a => emails.has(a.email));
  const blob = new Blob([JSON.stringify({ accounts: picked }, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'agy-switch-selected-' + new Date().toISOString().slice(0, 10) + '.json';
  a.click();
  URL.revokeObjectURL(a.href);
  toast('已导出 ' + picked.length + ' 个账号');
}
function removeAccount(btn) {
  const id = btn.dataset.id, email = btn.dataset.email;
  confirmAction(btn, {
    title: L('删除账号', 'Delete account'),
    html: L('把 <span class="cp-email">', 'Remove <span class="cp-email">') + esc(email) +
      L('</span> 从账号库删除？<br>不会退出 agy 当前登录，只是不再管理这个账号。',
        '</span> from the account library?<br>This does not sign out agy; it just stops managing this account.'),
    confirmText: L('删除', 'Delete'),
    onConfirm: async function () {
      try {
        await postJSON('/api/remove', { id: id });
        toast(L('已删除 ', 'Deleted ') + email);
        await refreshState();
      } catch (e) { toast(L('删除失败：', 'Delete failed: ') + e.message, true); }
    },
  });
}

