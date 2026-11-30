/* ============================== 用量统计 ============================== */
const USAGE_RANGES = [
  { key: 'd1', label: '今日', days: 1 },
  { key: 'h24', label: '24 小时', days: 1, hours: 24 },
  { key: 'd7', label: '近 7 天', days: 7 },
  { key: 'd14', label: '近 14 天', days: 14 },
  { key: 'd30', label: '近 30 天', days: 30 },
  { key: 'd90', label: '近 90 天', days: 90 },
  { key: 'd180', label: '近 180 天', days: 180 },
  { key: 'd360', label: '近 360 天', days: 360 },
];
const USAGE = { key: 'd7', days: 7, hours: 0, allQuota: false, logAll: false };
let USAGE_TAB = 'overview';
function setUsageTab(t) {
  USAGE_TAB = (t === 'detail') ? 'detail' : 'overview';
  if (USAGE.data) renderUsage();
}
(function () {
  const m = /#\/usage\?([^#]*)/.exec(location.hash) || [];
  const q = new URLSearchParams(m[1] || '');
  const hours = Math.round(Number(q.get('hours') || 0));
  const rawDays = q.get('days');
  if (isFinite(hours) && hours > 0) {
    USAGE.key = 'h24'; USAGE.days = 1; USAGE.hours = Math.max(1, Math.min(24, hours));
    return;
  }
  if (String(rawDays || '').toLowerCase() === 'all') { USAGE.key = 'all'; USAGE.days = 0; return; }
  const n = rawDays ? Number(rawDays) : Number(window.__usageDays || 7);
  if (isFinite(n) && n > 0) {
    USAGE.days = Math.min(3650, Math.round(n));
    const hit = USAGE_RANGES.find(r => !r.hours && r.days === USAGE.days);
    USAGE.key = hit ? hit.key : 'd' + USAGE.days;
  }
})();
function fmtTokens(n) {
  n = Number(n || 0);
  const units = [[1e9, 'B'], [1e6, 'M'], [1e3, 'k']];
  for (const [div, unit] of units) {
    if (Math.abs(n) >= div) return (n / div).toFixed(2) + unit;
  }
  return String(Math.round(n));
}
function fmtDT(iso) {
  if (!iso) return '';
  const t = Date.parse(iso);
  if (!isFinite(t)) return String(iso).slice(0, 16);
  const d = new Date(t);
  const p = x => String(x).padStart(2, '0');
  return (d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}
/* 额度条：剩余% 为主 + 紧凑倒计时（填充=剩余，绿≥50 黄≥20 红<20） */
function quotaUsedBar(b) {
  if (b.disabled) {
    return '<div class="ubar" title="' + esc(b.disabled_reason || '') + '">' +
      '<div class="uhead"><span class="uname">' + esc(b.label || b.short || b.id) + '</span>' +
      '<span class="uval t-amber">已停用</span>' +
      '<span class="ureset">' + esc(shortDisabled(b.disabled_reason)) + '</span></div>' +
      '<div class="utrack"><i class="c-amber" style="width:0%"></i></div></div>';
  }
  const remain = (b.remaining_pct === undefined) ? null : b.remaining_pct;
  const used = (b.used_pct === undefined) ? null : b.used_pct;
  const v = qParts(remain, used);
  const cd = b.reset_in || resetCompact(b.reset);
  const soon = cd === '即将重置';
  const title = (remain === null ? '额度未知'
      : '剩余 ' + remain.toFixed(1) + '% · 已用 ' + (used === null ? 100 - remain : used).toFixed(1) + '%') +
      (b.window_minutes ? ' · 窗口 ' + (b.window_minutes >= 10080 ? '每周' : b.window_minutes / 60 + ' 小时') : '') +
      (b.reset ? ' · ' + new Date(Date.parse(b.reset)).toLocaleString() : '');
  return '<div class="ubar" title="' + esc(title) + '">' +
    '<div class="uhead"><span class="uname">' + esc(b.label || b.short || b.id) + '</span>' +
    '<span class="uval t-' + v.cls + '">' + esc(v.text) + '</span>' +
    (b.burn_text ? '<span class="uburn" title="按最近几小时的消耗速度估算">≈' +
      esc(b.burn_text) + '后耗尽</span>' : '') +
    (cd ? '<span class="ureset' + (soon ? ' soon' : '') + '">' + esc(cd) + '后重置</span>' : '') + '</div>' +
    '<div class="utrack"><i class="c-' + v.cls + '" style="width:' + Math.max(0, Math.min(100, v.fill)) + '%"></i></div>' +
    '</div>';
}
function familyBlocksUsed(buckets) {
  const groups = [];
  const order = ['Gemini', 'Claude/GPT'];
  (buckets || []).forEach(b => {
    const fam = b.family || b.group || '其他';
    let g = groups.find(x => x.name === fam);
    if (!g) { g = { name: fam, items: [] }; groups.push(g); }
    g.items.push(b);
  });
  groups.sort((a, b) => {
    const ia = order.indexOf(a.name), ib = order.indexOf(b.name);
    return (ia < 0 ? 9 : ia) - (ib < 0 ? 9 : ib);
  });
  return groups.map(g => {
    const models = (g.items[0] && g.items[0].models) || [];
    const gdesc = (g.items[0] && g.items[0].group_description) || '';
    const sub = models.length ? models.join(', ') : (gdesc ? shortGroupNote(gdesc) : '');
    // Ultra：没有 5h 桶时不渲染空的 5 小时行
    return '<div class="fam"><div class="fl"><span class="dotm ' +
      (g.name === 'Gemini' ? 'emerald' : g.name === 'Claude/GPT' ? 'cyan' : 'rose') + '"></span>' +
      esc(g.name) + (sub ? '<span class="fmodels">' + esc(sub) + '</span>' : '') + '</div>' +
      g.items.map(b => quotaUsedBar(b)).join('') + '</div>';
  }).join('');
}
function burnSoon(a) {
  const list = ((a && a.quota_flat) || []).filter(b => b.burn_eta && b.burn_short);
  if (!list.length) return '';
  list.sort((x, y) => x.burn_eta - y.burn_eta);
  return list[0].burn_short;
}
function useBestAccount(btn) {
  const rec = STATE.data && STATE.data.recommend && STATE.data.recommend.overall;
  if (!rec) { toast('没有可用账号'); return; }
  toast('智能选号：' + rec.email + '（综合余量 ' + rec.score + '%）');
  switchTo(rec.id, btn);
}
function setUsageRange(key) {
  const r = USAGE_RANGES.find(x => x.key === key);
  if (!r) return;
  USAGE.key = r.key;
  USAGE.days = r.days;
  USAGE.hours = r.hours || 0;
  loadUsage();
}
async function loadUsage() {
  const pageEl = $('#page-usage');
  if (pageEl && !USAGE.data) pageEl.innerHTML = '<div class="card empty">正在加载用量统计…</div>';
  try {
    USAGE.data = await api('/api/usage?' + (USAGE.hours ? 'hours=' + USAGE.hours : 'days=' + (USAGE.days === 0 ? 'all' : USAGE.days)));
  } catch (e) {
    if (pageEl) pageEl.innerHTML = '<div class="card empty">加载失败：' + esc(e.message) +
      ' <button onclick="loadUsage()">重试</button></div>';
    return;
  }
  renderUsage();
}
function renderUsage() {
  const d = USAGE.data;
  if (!d) return;
  const ev = d.events || {};
  const t = d.totals || {};
  const tk = d.tokens || {};
  const tt = tk.totals || {};
  const hoursMode = !!tk.hours;
  const tdays = tk.days_data || {};
  const labels = tk.day_labels || [];
  const todayKey = labels.length ? labels[labels.length - 1] : '';
  const today = hoursMode
    ? (tk.today || { in: 0, cached: 0, out: 0, thoughts: 0, cost: 0 })
    : (tdays[todayKey] || {});
  const rangeName = UI_LANG === 'en'
    ? (hoursMode ? 'Last 24 hours' : (tk.all ? 'All time' : (USAGE.days === 1 ? 'Today' : 'Last ' + USAGE.days + ' days')))
    : (hoursMode ? '近 24 小时'
      : (tk.all ? '全部' : (USAGE.days === 1 ? '今日' : '近 ' + USAGE.days + ' 天')));

  // ---- 趋势桶：31 天以上按月聚合，保留每日活跃点阵
  const monthlyChart = !hoursMode && labels.length > 30;
  const xlab = k => hoursMode ? String(k).slice(0, 2) : String(k).slice(-2);
  const chartRows = [];
  if (monthlyChart) {
    const byMonth = new Map();
    labels.forEach(k => {
      const v = tdays[k] || {};
      const key = k.slice(0, 7);
      let row = byMonth.get(key);
      if (!row) {
        row = { key, label: key.slice(5) + '月', in: 0, cached: 0, out: 0,
                thoughts: 0, cost: 0, models: {} };
        byMonth.set(key, row);
      }
      row.in += v.in || 0;
      row.cached += v.cached || 0;
      row.out += v.out || 0;
      row.thoughts += v.thoughts || 0;
      row.cost += v.cost || 0;
      Object.entries(v.models || {}).forEach(([model, mu]) => {
        const target = row.models[model] || (row.models[model] = { in: 0, cached: 0, out: 0, thoughts: 0 });
        target.in += mu.in || 0;
        target.cached += mu.cached || 0;
        target.out += mu.out || 0;
        target.thoughts += mu.thoughts || 0;
      });
    });
    chartRows.push(...byMonth.values());
  } else {
    labels.forEach(k => {
      const v = tdays[k] || {};
      chartRows.push({ key: k, label: xlab(k), in: v.in || 0, cached: v.cached || 0,
                       out: v.out || 0, thoughts: v.thoughts || 0, cost: v.cost || 0,
                       models: v.models || {} });
    });
  }
  const dayTotals = chartRows.map(v => (v.in || 0) + (v.cached || 0) + (v.out || 0) + (v.thoughts || 0));
  const maxDayTok = Math.max.apply(null, dayTotals.concat([1]));
  const chartClass = monthlyChart ? 'chart-scroll monthly-chart' : 'chart-scroll';
  // 横轴标签抽稀：最多约 12 个刻度，避免 30 天时日期挤在一起或被裁切。
  const tickEvery = Math.max(1, Math.ceil(chartRows.length / 12));
  const showTick = i => chartRows.length <= 14 || i === 0 || i === chartRows.length - 1 || i % tickEvery === 0;
  const tokBars = chartRows.map((v, i) => {
    const tot = dayTotals[i] || 0;
    const H = 92;
    const h = tot ? Math.max(3, Math.round(tot / maxDayTok * H)) : 0;
    const seg = (val, cls) => tot ? '<i class="' + cls + '" style="height:' +
      Math.max(1, Math.round(val / tot * h)) + 'px"></i>' : '';
    return '<div class="col" title="' + v.key + '：' + fmtTokens(tot) + ' token">' +
      '<div class="stack">' + seg(v.in, 'seg-in') + seg(v.cached, 'seg-cache') +
      seg((v.out || 0) + (v.thoughts || 0), 'seg-out') + '</div>' +
      '<b>' + (showTick(i) ? esc(v.label) : '&nbsp;') + '</b></div>';
  }).join('');

  // ---- 24 小时分布：柱状图（高度表示用量，不再用颜色深浅）
  const hours = tk.hour_totals || new Array(24).fill(0);
  const maxHour = Math.max.apply(null, hours.concat([0]));
  const hourTotal = hours.reduce((a, b) => a + (b || 0), 0);
  const HOUR_LABELS = [0, 6, 12, 18, 23];
  const hourBars = hours.map((v, i) => {
    const h = maxHour ? Math.max(v ? 2 : 0, Math.round((v || 0) / maxHour * 88)) : 0;
    return '<div class="hb" title="' + i + ' 点：' + fmtTokens(v) + ' token">' +
      '<i style="height:' + h + 'px"></i><b>' + (HOUR_LABELS.includes(i) ? i + ' 时' : '') + '</b></div>';
  }).join('');

  // ---- 模型明细
  const modelRows = (tk.models || []).slice(0, 12).map(m => {
    const totIn = (m.in || 0) + (m.cached || 0);
    const hit = totIn ? (m.cached / totIn * 100) : 0;
    return '<tr><td title="' + esc(m.model || '') + '">' +
      esc((tk.model_labels || {})[m.model] || m.model || 'unknown') + '</td>' +
      '<td class="mono">' + (m.runs || 0) + '</td>' +
      '<td class="mono">' + fmtTokens(m.in) + '</td>' +
      '<td class="mono">' + fmtTokens(m.cached) + '</td>' +
      '<td class="mono">' + fmtTokens(m.out) + '</td>' +
      '<td class="mono">' + fmtTokens(m.thoughts) + '</td>' +
      '<td class="mono ' + (hit >= 80 ? 't-emerald' : hit >= 50 ? 't-amber' : 't-rose') + '">' +
        hit.toFixed(0) + '%</td>' +
      '<td class="mono t-cyan">$' + (m.cost || 0).toFixed(2) + '</td></tr>';
  }).join('');

  const perfRows = (ev.performance || []).slice(0, 12).map(p =>
    '<tr><td title="' + esc(p.model) + '">' + esc((tk.model_labels || {})[p.model] || p.model) + '</td>' +
    '<td class="mono">' + (p.samples || 0) + '</td>' +
    '<td class="mono">' + (p.p50_tps == null ? '—' : Math.round(p.p50_tps)) + '</td>' +
    '<td class="mono">' + (p.p95_tps == null ? '—' : Math.round(p.p95_tps)) + '</td>' +
    '<td class="mono">' + (p.p50_seconds == null ? '—' : p.p50_seconds.toFixed(1) + 's') + '</td></tr>').join('');

  // ---- 项目排行
  const projList = tk.projects || [];
  const projTotal = projList.reduce((a, p) => a + (p.tokens || 0), 0) || 1;
  const projRows = projList.slice(0, 10).map(p =>
    '<tr><td title="' + esc(p.path || '') + '">' + esc(p.name || '—') + '</td>' +
    '<td class="mono">' + (p.runs || 0) + '</td>' +
    '<td class="mono">' + fmtTokens(p.tokens) + '</td>' +
    '<td class="mono">' + ((p.tokens || 0) / projTotal * 100).toFixed(1) + '%</td>' +
    '<td class="mono t-cyan">$' + (p.cost || 0).toFixed(2) + '</td></tr>').join('');

  // ---- 成本趋势（与 token 趋势同桶）
  const costVals = chartRows.map(v => v.cost || 0);
  const maxCost = Math.max.apply(null, costVals.concat([1]));
  const showCostLabel = chartRows.length <= 14;
  const costBars = chartRows.map((v, i) => {
    const value = costVals[i] || 0;
    return '<div class="col" title="' + v.key + '：$' + value.toFixed(2) + '">' +
      '<b class="cv">' + (showCostLabel ? (value >= 100 ? '$' + Math.round(value) : value >= 1 ? '$' + value.toFixed(0) : '') : '') + '</b>' +
      '<i style="height:' + Math.max(2, Math.round(value / maxCost * 74)) + 'px"></i>' +
      '<b>' + (showTick(i) ? esc(v.label) : '&nbsp;') + '</b></div>';
  }).join('');

  // ---- 逐请求明细（用量页「明细」用）
  const evRowArr = (ev.rows || []).map(r =>
    '<tr><td class="mono">' + esc(r.time) + '</td>' +
    '<td title="' + esc(r.model || '') + '">' + esc(r.model_label || r.model || '') + '</td>' +
    '<td class="mono t-cyan">$' + (r.cost || 0).toFixed(4) + '</td>' +
    '<td class="mono">' + (r.input || 0).toLocaleString() + '</td>' +
    '<td class="mono">' + (r.output || 0).toLocaleString() + '</td>' +
    '<td class="mono">' + fmtTokens(r.cached) + '</td>' +
    '<td class="mono muted">—</td>' +
    '<td class="mono ' + ((r.hit_rate || 0) >= 90 ? 't-emerald' : (r.hit_rate || 0) >= 60 ? 't-amber' : 't-rose') + '">' +
      (r.hit_rate === null || r.hit_rate === undefined ? '—' : r.hit_rate.toFixed(1) + '%') + '</td>' +
    '<td class="mono">' + (r.speed ? '≈' + r.speed + ' tok/s' : '—') + '</td>' +
    '<td class="mono">' + (r.gap ? '≈' + r.gap + 's' : '—') + '</td>' +
    '<td class="mono">' + (r.dur ? '≈' + r.dur + 's' : '—') + '</td></tr>');
  const evRows = evRowArr.slice(0, 30).join('');

  // ---- 额度（tokdash 显示模型：已用% + 剩余 + 重置）
  const maxUsed = a => Math.max.apply(null, (a.buckets || [])
    .map(b => b.used_pct === null || b.used_pct === undefined ? -1 : b.used_pct).concat([-1]));
  let quotaAccs = (d.accounts || []).filter(a => (a.buckets || []).length);
  quotaAccs.sort((x, y) => maxUsed(y) - maxUsed(x));
  const withUsage = quotaAccs.filter(a => maxUsed(a) >= 1);
  const shownAccs = USAGE.allQuota ? quotaAccs : (withUsage.length ? withUsage : quotaAccs);
  const hiddenCount = quotaAccs.length - shownAccs.length;
  const quotaAccounts = shownAccs.map(a =>
    '<div class="qacct"><div class="qacct-h"><span class="em">' + esc(a.email) + '</span>' +
    '<span class="tag ' + (a.quota_error ? 'bad' : 'info') + '">' + esc(a.plan || '未知套餐') + '</span></div>' +
    familyBlocksUsed(a.buckets) + '</div>').join('');

  // ---- 账号调用表
  const callRows = (d.accounts || []).map(a => {
    const hm = a.history || {};
    const pick = ['gemini-5h', 'gemini-weekly', '3p-5h', '3p-weekly'].filter(id => hm[id] && hm[id].length > 1)[0];
    const points = pick ? hm[pick] : null;
    return '<tr><td class="wraptd"><div style="font-weight:600">' + esc(a.email) + '</div>' +
      '<div class="muted" style="font-size:11px">' + esc(a.plan || '') + '</div></td>' +
      '<td class="mono">' + a.today + '</td><td class="mono">' + a.window + '</td>' +
      '<td class="mono">' + a.sessions + '</td>' +
      '<td class="muted">' + esc(a.last_call_text) + '</td>' +
      '<td style="min-width:140px">' + sparkline(points, 128, 28) + '</td></tr>';
  }).join('');

  const hitRate = tk.cache_hit_rate;
  // ---- 模型生态占比（Top 5）
  const mlabels = tk.model_labels || {};
  const allModels = tk.models || [];
  const allTok = allModels.reduce((x, m) => x + (m.in || 0) + (m.cached || 0) + (m.out || 0) + (m.thoughts || 0), 0);
  const modelShare = allModels.slice(0, 5).map(m => {
    const tok = (m.in || 0) + (m.cached || 0) + (m.out || 0) + (m.thoughts || 0);
    const p = allTok ? tok / allTok * 100 : 0;
    return '<div class="mrow"><span class="mnm" title="' + esc(m.model || '') + '">' +
      esc(mlabels[m.model] || m.model || 'unknown') + '</span>' +
      '<span class="mtr"><i style="width:' + p.toFixed(1) + '%"></i></span>' +
      '<b>' + p.toFixed(1) + '%</b><span class="mcost">$' + (m.cost || 0).toFixed(2) + '</span></div>';
  }).join('') || '<div class="empty">暂无模型数据</div>';
  // ---- 分模型吞吐（Top 3，与趋势桶同粒度）
  const top3 = allModels.slice(0, 3).map(m => m.model);
  const segCls = ['seg-in', 'seg-cache', 'seg-out'];
  const modelStack = chartRows.length <= 31 ? chartRows.map((row, i) => {
    const dm = row.models || {};
    const vals = top3.map(mm => {
      const v = dm[mm] || {};
      return (v.in || 0) + (v.cached || 0) + (v.out || 0) + (v.thoughts || 0);
    });
    const tot = vals.reduce((x, y) => x + y, 0);
    const h = tot ? Math.max(3, Math.round(tot / maxDayTok * 92)) : 0;
    return '<div class="col" title="' + row.key + '：' + fmtTokens(tot) + ' token"><div class="stack">' +
      vals.map((v, i) => v ? '<i class="' + segCls[i] + '" style="height:' +
        Math.max(1, Math.round(v / tot * h)) + 'px"></i>' : '').join('') +
      '</div><b>' + (showTick(i) ? esc(row.label) : '&nbsp;') + '</b></div>';
  }).join('') : '';
  const modelLegend = top3.map((mm, i) =>
    '<span class="lg"><i class="' + segCls[i] + '"></i>' + esc(mlabels[mm] || mm) + '</span>').join('');
  const todayOnly = USAGE.days === 1 && !hoursMode;
  const shareCard = '<div class="card"><h2>模型生态占比 <span class="sub">Top 5 · 按 token</span></h2>' +
    modelShare +
    '<div class="legend-row"><span class="muted">合计 $' + (tt.cost || 0).toFixed(2) +
    ' · 缓存节省 $' + (tt.saved || 0).toFixed(2) + '</span></div></div>';
  const thrCard = '<div class="card"><h2>分模型 Token 吞吐 <span class="sub">Top 3 · ' +
    (monthlyChart ? '按月' : hoursMode ? '按小时' : '按天') + '</span></h2>' +
    (modelStack
      ? '<div class="' + chartClass + '"><div class="tokbars">' + modelStack + '</div></div><div class="legend-row">' + modelLegend + '</div>'
      : '<div class="empty">当前区间过长（' + labels.length + ' 天），切到近 7 / 30 天查看</div>') +
    '</div>';
  // ---- 13 周活跃点阵
  let heat13 = '';
  if (!hoursMode && labels.length > 30) {
    const vals = labels.map(k => {
      const v = tdays[k] || {};
      return (v.in || 0) + (v.cached || 0) + (v.out || 0) + (v.thoughts || 0);
    });
    const maxV = Math.max.apply(null, vals.concat([1]));
    const maxLg = Math.log10(1 + maxV);
    const lvl = v => v === 0 ? 0 : Math.min(4, Math.max(1, Math.ceil(Math.log10(1 + v) / maxLg * 4)));
    const firstDow = labels.length ? (new Date(labels[0] + 'T00:00:00').getDay() + 6) % 7 : 0;
    const cells = labels.map((k, i) => {
      const idx = i + firstDow;
      return '<div class="hcell13 lv' + lvl(vals[i]) + '" style="grid-column:' + (Math.floor(idx / 7) + 1) +
        ';grid-row:' + (idx % 7 + 1) + '" title="' + k + '：' + fmtTokens(vals[i]) + ' token"></div>';
    }).join('');
    const weeks = Math.ceil((labels.length + firstDow) / 7);
    const activeDays = vals.filter(v => v > 0).length;
    heat13 = '<div class="card" style="margin-top:14px">' +
      '<h2>' + (labels.length <= 98 ? '13 周活跃点阵' : '活跃点阵') +
        ' <span class="sub">近 ' + labels.length + ' 天 · 活跃 ' + activeDays + ' 天</span></h2>' +
      '<div class="heat13" style="--weeks:' + weeks + '">' + cells + '</div>' +
      '<div class="legend-row"><span class="muted">少</span>' +
        '<span class="hcell13 lv0"></span><span class="hcell13 lv1"></span><span class="hcell13 lv2"></span>' +
        '<span class="hcell13 lv3"></span><span class="hcell13 lv4"></span>' +
        '<span class="muted">多</span><span class="muted" style="margin-left:auto">首次统计约 1 秒，之后走磁盘缓存</span></div></div>';
  }
  const usageStat = (iconName, tone, val, label, sub, subOk) =>
    '<div class="am-stat usage-stat">' +
      '<div class="am-stat-label">' + label + '</div>' +
      '<div class="am-stat-val">' + val + '</div>' +
      (sub ? '<div class="am-stat-sub ' + (subOk ? 'ok' : '') + '">' + sub + '</div>' : '') +
    '</div>';
  const tabBar = '<div class="seg" style="margin:0 0 14px">' +
    [['overview', '概览'], ['detail', '明细']].map(p =>
      '<button class="seg-btn' + (USAGE_TAB === p[0] ? ' on' : '') +
      '" onclick="setUsageTab(\'' + p[0] + '\')">' + p[1] + '</button>').join('') + '</div>';
  const rangeSeg = USAGE_RANGES.map(r =>
    '<button class="seg-btn' + (USAGE.key === r.key ? ' on' : '') + '" onclick="setUsageRange(\'' + r.key + '\')">' +
    r.label + '</button>').join('');
  $('#page-usage').innerHTML =
    '<div class="am-dash-head">' +
      '<div><h1 class="am-page-title">用量统计</h1>' +
      '<div class="am-page-sub">来自 agy 会话库 gen_metadata · 成本按公开 API 单价估算，订阅账号实际不按 token 计费</div></div>' +
      '<div class="am-head-actions"><span class="seg">' + rangeSeg + '</span>' +
      '<button class="am-btn-primary" onclick="loadUsage()">刷新</button></div>' +
    '</div>' +
    tabBar +
    '<div class="am-stat-row cols-4">' +
      usageStat('terminal', 'amber', '$' + (tt.cost || 0).toFixed(2), '估算成本',
        (todayOnly ? '今日 $' + (today.cost || 0).toFixed(2) + ' · ' : '') +
        '按 API 单价 · 缓存节省 $' + (tt.saved || 0).toFixed(2), true) +
      usageStat('activity', 'blue', (tt.runs || 0).toLocaleString(), '生成次数',
        '会话库逐次生成统计') +
      usageStat('gauge', 'cyan', fmtTokens(todayOnly
          ? (today.in || 0) + (today.cached || 0) + (today.out || 0) + (today.thoughts || 0)
          : tk.total_tokens),
        todayOnly ? '今日 Token' : (UI_LANG === 'en' ? (tk.all ? 'All-time Tokens' : rangeName + ' Tokens') : (tk.all ? '全部' : rangeName) + ' Token'),
        (UI_LANG === 'en' ? 'Input ' : '输入 ') + fmtTokens(todayOnly ? today.in : tt.in) +
        (UI_LANG === 'en' ? ' · Cached ' : ' · 缓存 ') + fmtTokens(todayOnly ? today.cached : tt.cached) +
        (UI_LANG === 'en' ? ' · Output ' : ' · 输出 ') + fmtTokens(todayOnly ? today.out : tt.out)) +
      usageStat('sparkles', (hitRate && hitRate >= 80) ? 'green' : 'amber',
        hitRate === null || hitRate === undefined ? '—' : hitRate.toFixed(1) + '%',
        '缓存命中率', '缓存读 ' + fmtTokens(tt.cached) + ' / 输入 ' + fmtTokens(tt.in), hitRate >= 80) +
    '</div>' +
    (USAGE_TAB === 'overview' ? (
    ((USAGE.days === 1 && !hoursMode) ? '' : '<div class="grid two" style="margin-top:14px">' +
      '<div class="card"><h2>' + (monthlyChart ? '按月 token' : hoursMode ? '按小时 token' : '按日 token') + ' <span class="sub">' +
        (UI_LANG === 'en'
          ? (hoursMode ? 'Last 24 hours · ' + labels.length + ' hours' : (tk.all ? 'All ' + labels.length + ' days' : 'Last ' + (tk.days || USAGE.days) + ' days'))
          : (hoursMode ? '近 24 小时 · ' + labels.length + ' 个小时' : (tk.all ? '全部 ' + labels.length + ' 天' : '近 ' + (tk.days || USAGE.days) + ' 天'))) + '</span></h2>' +
        '<div class="chart-shell"><div class="chart-y"><span>' + fmtTokens(maxDayTok) + '</span><span>' + fmtTokens(maxDayTok / 2) + '</span><span>0</span></div>' +
        '<div class="chart-plot"><div class="chart-grid"><i></i><i></i><i></i></div>' +
        '<div class="' + chartClass + '"><div class="tokbars">' + (tokBars || '<div class="empty">暂无数据</div>') + '</div></div></div></div>' +
        '<div class="legend-row"><span class="lg"><i class="seg-in"></i>输入</span>' +
        '<span class="lg"><i class="seg-cache"></i>缓存读</span>' +
        '<span class="lg"><i class="seg-out"></i>输出+思考</span>' +
        '<span class="muted" style="margin-left:auto">峰值 ' + fmtTokens(maxDayTok) + '</span></div></div>' +
      '<div class="card"><h2>成本 · ' + (monthlyChart ? '按月' : hoursMode ? '按小时' : '按天') + ' <span class="sub">按公开 API 价估算</span></h2>' +
        '<div class="chart-shell"><div class="chart-y"><span>$' + maxCost.toFixed(maxCost >= 10 ? 0 : 2) + '</span><span>$' + (maxCost / 2).toFixed(maxCost >= 10 ? 0 : 2) + '</span><span>$0</span></div>' +
        '<div class="chart-plot"><div class="chart-grid"><i></i><i></i><i></i></div>' +
        '<div class="' + chartClass + '"><div class="bars">' + (costBars || '<div class="empty">暂无数据</div>') + '</div></div></div></div>' +
        '<div class="legend-row"><span class="muted">峰值 $' + maxCost.toFixed(2) + '</span>' +
        '<span class="muted" style="margin-left:auto">' +
        (UI_LANG === 'en'
          ? (tk.all ? 'All-time total $' : (hoursMode ? '24h total $' : USAGE.days + 'd total $'))
          : (tk.all ? '全部' : (hoursMode ? '24 小时' : USAGE.days + ' 天')) + '合计 $') +
        costVals.reduce((a, b) => a + b, 0).toFixed(2) + '</span></div></div>') +
    '</div>' +
    (hoursMode ? '' : '<div class="grid" style="margin-top:14px"><div class="card">' +
      '<h2>24 小时分布 <span class="sub">全部模型 · ' + esc(hoursMode ? '近 24 小时' : rangeName) + '</span></h2>' +
      (hourTotal ? '<div class="chart-shell"><div class="chart-y"><span>' + fmtTokens(maxHour) + '</span><span>' + fmtTokens(maxHour / 2) + '</span><span>0</span></div>' +
        '<div class="chart-plot"><div class="chart-grid"><i></i><i></i><i></i></div>' +
        '<div class="hourbars">' + hourBars + '</div></div></div>' : '<div class="empty">暂无小时数据</div>') +
      '<div class="legend-row"><span class="muted">峰值 ' + fmtTokens(maxHour) + ' token</span>' +
        '<span class="muted" style="margin-left:auto">合计 ' + fmtTokens(hourTotal) + ' token</span></div>' +
      '<div class="notice">' + esc(tk.note || '') + '</div></div></div>') +
    '<div class="' + (todayOnly ? 'grid' : 'grid two') + '" style="margin-top:14px">' +
      shareCard + (todayOnly ? '' : thrCard) +
    '</div>' + heat13
    ) : '') +
    (USAGE_TAB === 'detail' ? (
    '<div class="card" style="margin-top:14px;padding:4px 0 0">' +
      '<div class="cardhead"><h2 style="margin:12px 14px 6px">模型明细 <span class="sub">真实 token 计数</span></h2></div>' +
      '<div class="table-wrap"><table><thead><tr><th>模型</th><th>生成</th><th>输入</th><th>缓存读</th><th>输出</th><th>思考</th><th>命中</th><th>估算</th></tr></thead>' +
      '<tbody>' + (modelRows || '<tr><td colspan="8" class="empty">暂无 token 记录</td></tr>') + '</tbody></table></div></div>' +
    '<div class="card" style="margin-top:14px;padding:4px 0 0">' +
      '<div class="cardhead"><h2 style="margin:12px 14px 6px">模型性能 <span class="sub">最近最多 200 条样本 · 估算</span></h2></div>' +
      '<div class="table-wrap"><table><thead><tr><th>模型</th><th>样本</th><th>p50 tok/s</th><th>p95 tok/s</th><th>p50 耗时</th></tr></thead>' +
      '<tbody>' + (perfRows || '<tr><td colspan="5" class="empty">暂无性能样本</td></tr>') + '</tbody></table></div></div>' +
    (projRows ? '<div class="card" style="margin-top:14px;padding:4px 0 0">' +
      '<div class="cardhead"><h2 style="margin:12px 14px 6px">项目排行 <span class="sub">按工作区聚合</span></h2></div>' +
      '<div class="table-wrap"><table><thead><tr><th>项目</th><th>生成</th><th>Token</th><th>占比</th><th>估算</th></tr></thead>' +
      '<tbody>' + projRows + '</tbody></table></div></div>' : '') +
    '<div class="card" style="margin-top:14px"><div class="notice">'
      + '逐条调用与失败排查在 <a href="#/requests" style="color:var(--cyan)">请求日志</a>；'
      + '每个账号的额度在 <a href="#/accounts" style="color:var(--cyan)">账号</a>。</div></div>'
    ) : '');
}

