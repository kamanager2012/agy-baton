/* ============================== 请求日志 ============================== */
const L = (zh, en) => UI_LANG === 'en' ? en : zh;
const REQ = { tab: 'logs', days: 7, model: '', status: '', account: '', size: 20, page: 1, data: null, cols: null, detail: null };
let REQ_PROVIDER = '';
let REQ_PROVIDER_TITLE = '';
let REQ_HIT_HELP = '';
let REQ_HIT_BODY = '';
let REQ_SPEED_HELP = '';
let REQ_TTFT_HELP = '';
let REQ_DUR_HELP = '';
let REQ_ACCT_HELP = '';
let REQ_ACCT_BODY = '';
let REQ_NOTE = '';
/* 这些文案要在渲染时按当前语言取，不能在脚本加载时求值（那时 UI_LANG 还没定）。 */
function reqSyncText() {
  REQ_PROVIDER = L('会话日志', 'session log');
  REQ_PROVIDER_TITLE = L(
    'Antigravity · 会话日志\n没开路由时从客户端的会话日志读取，分不出具体是哪家供应商',
    'Antigravity · session log\nWithout routing this comes from the client session log, so the concrete provider is unknown.');
  REQ_HIT_HELP = L('命中率怎么算', 'How the hit rate is calculated');
  REQ_HIT_BODY = L(
    '缓存命中 ÷（新增输入 + 缓存写入 + 缓存命中）。agy 不记录缓存写入，按「新增输入 + 缓存命中」计算。',
    'Cache hit ÷ (new input + cache write + cache hit). agy does not record cache writes, so it is computed from new input + cache hit.');
  REQ_SPEED_HELP = L(
    '每秒输出多少 token，从首字算到结束。只算输出不少于 200 token 的请求；思考过程不外露的模型是近似值。带 ≈ 的是没开路由时从 agy 本地会话日志读出的耗时：等首字的时间也算在内，所以偏低。',
    'Output tokens per second, from first token to end. Only requests with at least 200 output tokens; models that hide thinking get an approximation. ≈ means duration read from the local agy session log without routing: first-token wait is included, so it is a lower bound.');
  REQ_TTFT_HELP = L(
    '从请求创建到开始输出。带 ≈ 的是没开路由时从 agy 本地会话日志读出的，不是代理实测；含客户端和上游排队时间。',
    'Time from request start to first output. ≈ means read from the local agy session log without routing, not measured by a proxy; client and upstream queueing time is included.');
  REQ_DUR_HELP = L(
    '从请求创建到本轮输出结束。带 ≈ 的是没开路由时从 agy 本地会话日志读出的。',
    'Time from request start to the end of this output. ≈ means read from the local agy session log without routing.');
  REQ_ACCT_HELP = L('账号归属怎么来的', 'How accounts are attributed');
  REQ_ACCT_BODY = L(
    '按本工具的切号历史做时间区间估算：一条请求属于它时间戳之前最近一次切换到的账号。会话日志本身不记录账号，' +
      '在别处重新登录 agy 造成的切换无法归属；这里只是估算，不是计费凭证。',
    'Estimated from this tool\'s account-switch history: a request belongs to the account most recently switched to before its timestamp. ' +
      'The session log itself has no account field; switches made outside this tool cannot be attributed. This is an estimate, not a billing record.');
  REQ_NOTE = L(
    '数据来源：agy 会话日志（brain/<会话>/.system_generated/logs/transcript_full.jsonl）的 token 与时间，加上原生会话库的毫秒级首字 / 流式耗时——每个模型请求一行。' +
      '缓存命中是会话日志里的 cache_read，新增输入不含缓存；缓存写入 agy 不记录（—）；成本按公开价目表折算，不是官方账单。' +
      '速度 / 首字 / 总耗时来自本地会话日志、不是代理实测，带 ≈；速度只估输出不少于 200 token、耗时不少于 1 秒的请求。' +
      '「账号」列是按本工具切号历史的时间区间估算，会话日志不含账号，外部切换无法归属。',
    'Source: tokens and timestamps from the agy session log (brain/<session>/.system_generated/logs/transcript_full.jsonl), plus millisecond first-token / streaming durations from the native conversation store — one row per model request. ' +
      'Cache hit is cache_read from the session log; new input excludes cache. agy does not record cache writes (—). Costs are estimated from a public price table, not an official bill. ' +
      'Speed / TTFT / duration come from the local session log, not a proxy, hence ≈; speed is only estimated for requests with at least 200 output tokens and at least 1 second of duration. ' +
      'The Account column is estimated from this tool\'s switch history; the session log has no account field and external switches cannot be attributed.');
}

function reqPad2(n) { return String(n).padStart(2, '0'); }
function reqTime(ts) {
  const d = new Date(ts * 1000), now = new Date();
  const clock = reqPad2(d.getHours()) + ':' + reqPad2(d.getMinutes());
  if (d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()) {
    return clock + ':' + reqPad2(d.getSeconds());
  }
  return reqPad2(d.getMonth() + 1) + '-' + reqPad2(d.getDate()) + ' ' + clock;
}
function reqFullTime(ts) {
  const d = new Date(ts * 1000), p = reqPad2;
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' +
    p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}
function reqMoney(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  if (Math.abs(n) < 0.01) return '$' + Number(n.toFixed(4));
  if (Math.abs(n) < 1) return '$' + Number(n.toFixed(3));
  return '$' + n.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}
function reqTok(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v), abs = Math.abs(n);
  if (abs < 10000) return Math.round(n).toLocaleString('en-US');
  const units = [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']];
  for (let i = 0; i < units.length; i++) {
    if (abs >= units[i][0]) {
      let scaled = Number((n / units[i][0]).toPrecision(3));
      if (Math.abs(scaled) >= 1000 && i > 0) { scaled = Number((n / units[i - 1][0]).toPrecision(3)); i -= 1; }
      return scaled + units[i][1];
    }
  }
  return String(n);
}
function reqHelpMark(title, body) {
  return ' <span class="req-help" title="' + esc(title + '\n' + body) + '">?</span>';
}
function reqHit(rate) {
  if (rate === null || rate === undefined) return '—';
  const percent = Math.max(0, Math.min(100, Number(rate)));
  if (percent >= 99.95) return '100%';
  return (Math.floor(percent * 10) / 10).toFixed(1) + '%';
}
function reqSpeed(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  return (n >= 1 ? Math.round(n).toString() : n.toFixed(1)) + 'tok/s';
}
function reqSecs(ms) {
  if (ms === null || ms === undefined) return '—';
  return (Number(ms) / 1000).toFixed(1) + 's';
}
/* ---- 请求日志的列：与 cc-switch 的 requestLogColumns 对齐，时间锁死，其余可开关，状态码默认关 ---- */
const REQ_COLS = [
  ['time', 0], ['app', 0], ['provider', 0], ['account', 0], ['model', 0],
  ['cost', 1], ['input', 1], ['output', 1], ['cached', 1], ['cacheWrite', 1], ['hitRate', 1],
  ['speed', 2], ['first', 2], ['total', 2], ['status', 3],
];
const REQ_COLS_KEY = 'agy_baton_req_cols_v1';
const REQ_COLS_LEGACY_KEY = 'agy_switch_req_cols_v1';
function reqColsLoad() {
  const out = {};
  REQ_COLS.forEach(function (c) { out[c[0]] = c[0] !== 'status' && c[0] !== 'account'; });
  try {
    const saved = JSON.parse(localStorage.getItem(REQ_COLS_KEY) || localStorage.getItem(REQ_COLS_LEGACY_KEY) || 'null');
    if (saved && typeof saved === 'object') {
      Object.keys(out).forEach(function (k) { if (k in saved) out[k] = !!saved[k]; });
    }
  } catch (e) { /* 存储坏了就用默认 */ }
  out.time = true;
  return out;
}
function reqColsSave() { try { localStorage.setItem(REQ_COLS_KEY, JSON.stringify(REQ.cols)); } catch (e) {} }
function reqColVisible(id) { return id === 'time' || !!((REQ.cols || {})[id]); }
function setReqCol(id, on) {
  if (id === 'time') return;
  REQ.cols[id] = !!on; reqColsSave(); renderRequests();
}
function reqColLabels() {
  return {
    time: [L('时间', 'Time'), ''],
    app: [L('应用', 'App'), ''],
    provider: [L('供应商', 'Provider'), ''],
    account: [L('账号', 'Account'), REQ_ACCT_HELP + '\n' + REQ_ACCT_BODY],
    model: [L('模型', 'Model'), ''],
    cost: [L('成本', 'Cost'), ''],
    input: [L('新增输入', 'New input'), ''],
    output: [L('输出', 'Output'), ''],
    cached: [L('缓存命中', 'Cache hit'), ''],
    cacheWrite: [L('缓存写入', 'Cache write'), L('agy 不记录缓存写入', 'agy does not record cache writes')],
    hitRate: [L('命中率', 'Hit rate'), REQ_HIT_HELP + '\n' + REQ_HIT_BODY],
    speed: [L('速度', 'Speed'), REQ_SPEED_HELP],
    first: [L('首字', 'TTFT'), REQ_TTFT_HELP],
    total: [L('总耗时', 'Duration'), REQ_DUR_HELP],
    status: [L('状态码', 'Status'), L('会话日志导入的行统一记为 200', 'Session-log rows are recorded as 200')],
  };
}
function reqTab(id, label, count) {
  return '<button class="req-tab' + (REQ.tab === id ? ' on' : '') + '" onclick="setReqTab(\'' + id + '\')">' +
    '<span>' + label + '</span>' +
    (count === null || count === undefined ? '' : '<span class="req-count">' + Number(count).toLocaleString('en-US') + '</span>') +
    '</button>';
}
function setReqTab(tab) { REQ.tab = tab; if (REQ.data) renderRequests(); else loadRequests(); }
function reqSkeleton() {
  let rows = '';
  for (let i = 0; i < 8; i++) rows += '<div class="req-skel-row"></div>';
  return '<div class="card req-skel"><div class="req-skel-head"></div>' + rows + '</div>';
}
async function loadRequests(page) {
  if (page) REQ.page = page;
  const host = $('#page-requests');
  if (host && !REQ.data) host.innerHTML = reqSkeleton();
  const q = '/api/requests?days=' + REQ.days + '&page=' + REQ.page + '&size=' + REQ.size +
    (REQ.model ? '&model=' + encodeURIComponent(REQ.model) : '') +
    (REQ.status ? '&status=' + encodeURIComponent(REQ.status) : '') +
    (REQ.account ? '&account=' + encodeURIComponent(REQ.account) : '');
  try {
    REQ.data = await api(q);
  } catch (e) {
    if (host) host.innerHTML = '<div class="card empty">' + L('加载失败：', 'Load failed: ') + esc(e.message) +
      ' <button onclick="loadRequests()">' + L('重试', 'Retry') + '</button></div>';
    return;
  }
  renderRequests();
}
function reqVisibleCols() {
  let lastGroup = 0;
  const out = [];
  REQ_COLS.forEach(function (c) {
    if (!reqColVisible(c[0])) return;
    out.push({ id: c[0], group: c[1], grp: c[1] > 0 && c[1] !== lastGroup });
    lastGroup = c[1];
  });
  return out;
}
function reqThead(cols) {
  const labels = reqColLabels();
  return cols.map(function (c) {
    const lab = labels[c.id], help = lab[1];
    const cls = (c.group > 0 ? 'num' : '') + (c.grp ? ' req-grp' : '');
    let inner = lab[0];
    if (help) inner += reqHelpMark(lab[0], help);
    return '<th class="' + cls + '"' + (help ? ' title="' + esc(help) + '"' : '') + '>' + inner + '</th>';
  }).join('');
}
function reqCell(id, r, full) {
  const cacheable = (r.input || 0) + (r.cached || 0);
  const hitTitle = cacheable
    ? L('缓存命中 ', 'Cache hit ') + Number(r.cached || 0).toLocaleString('en-US') +
      L(' / 可缓存输入 ', ' / cacheable input ') + Number(cacheable).toLocaleString('en-US')
    : '';
  const est = function (v) { return v === null || v === undefined ? '—' : '≈' + reqSecs(v); };
  switch (id) {
    case 'time': return '<td class="mono" title="' + full + '">' + reqTime(r.ts) + '</td>';
    case 'app': return '<td><span class="req-app"><i class="req-dot"></i>Antigravity</span></td>';
    case 'provider': return '<td><span class="req-prov" title="' + esc(REQ_PROVIDER_TITLE) + '">' + REQ_PROVIDER + '</span></td>';
    case 'account': return '<td class="req-acct" title="' + esc(REQ_ACCT_BODY) + '">' +
      (r.account ? esc(r.account) : '<span class="is-nil">—</span>') + '</td>';
    case 'model': return '<td class="mono req-model" title="' + esc(r.model_label || r.model) + '">' + esc(r.model || '—') + '</td>';
    case 'cost': return '<td class="num req-cost">' + reqMoney(r.cost) + '</td>';
    case 'input': return '<td class="num" title="' + Number(r.input || 0).toLocaleString('en-US') + '">' + reqTok(r.input) + '</td>';
    case 'output': return '<td class="num" title="' + Number(r.output || 0).toLocaleString('en-US') + '">' + reqTok(r.output) + '</td>';
    case 'cached': return '<td class="num' + ((r.cached || 0) > 0 ? '' : ' is-nil') + '" title="' + hitTitle + '">' +
      ((r.cached || 0) > 0 ? reqTok(r.cached) : '—') + '</td>';
    case 'cacheWrite': return '<td class="num is-nil" title="' + esc(L('agy 不记录缓存写入', 'agy does not record cache writes')) + '">—</td>';
    case 'hitRate': return '<td class="num' + (r.hit_rate === null ? ' is-nil' : '') + '" title="' + hitTitle + '">' + reqHit(r.hit_rate) + '</td>';
    case 'speed': return '<td class="num">' + (r.speed === null || r.speed === undefined ? '<span class="is-nil">—</span>' : '≈' + reqSpeed(r.speed)) + '</td>';
    case 'first': return '<td class="num">' + (r.first === null || r.first === undefined ? '<span class="is-nil">—</span>' : est(r.first)) + '</td>';
    case 'total': return '<td class="num">' + (r.total === null || r.total === undefined ? '<span class="is-nil">—</span>' : est(r.total)) + '</td>';
    case 'status': return '<td class="num"><span class="req-code">' + (r.status || 200) + '</span></td>';
  }
  return '<td></td>';
}
function reqLogRows(d, cols) {
  const rows = d.rows || [];
  if (!rows.length) {
    return '<tr><td colspan="' + cols.length + '" class="req-empty">' + L('这个窗口没有请求记录', 'No request records in this window') + '</td></tr>';
  }
  return rows.map(function (r, i) {
    const full = reqFullTime(r.ts);
    const cells = cols.map(function (c) {
      const html = reqCell(c.id, r, full);
      return c.grp ? html.replace('class="', 'class="req-grp ') : html;
    }).join('');
    return '<tr class="req-row" onclick="reqOpenDetail(' + i + ')" title="' +
      esc(L('点击查看请求详情', 'Click for request details')) + '">' + cells + '</tr>';
  }).join('');
}
function reqPager(d) {
  const pages = Math.max(1, d.pages || 1), total = d.total || 0;
  const opts = [20, 50, 100].map(function (n) {
    return '<option value="' + n + '"' + (REQ.size === n ? ' selected' : '') + '>' +
      L('每页 ' + n + ' 条', n + ' / page') + '</option>';
  }).join('');
  return '<div class="req-pager">' +
    '<span>' + L('共 ' + total.toLocaleString('en-US') + ' 条', total.toLocaleString('en-US') + ' records') + '</span>' +
    '<select onchange="REQ.size=+this.value;REQ.page=1;loadRequests()">' + opts + '</select>' +
    '<div class="req-pager-gap"></div>' +
    '<button class="req-nav" ' + (REQ.page <= 1 ? 'disabled' : '') +
      ' onclick="loadRequests(' + (REQ.page - 1) + ')" aria-label="' + L('上一页', 'Previous page') + '">‹</button>' +
    '<input class="req-pagein" type="number" min="1" max="' + pages + '" value="' + REQ.page + '"' +
      ' onchange="var n=parseInt(this.value,10);if(n>=1&&n<=' + pages + ')loadRequests(n)">' +
    '<span class="req-pages">/ ' + pages + '</span>' +
    '<button class="req-nav" ' + (REQ.page >= pages ? 'disabled' : '') +
      ' onclick="loadRequests(' + (REQ.page + 1) + ')" aria-label="' + L('下一页', 'Next page') + '">›</button>' +
    '</div>';
}
function reqStatsTable(kind, list) {
  const nameTh = kind === 'provider'
    ? L('供应商', 'Provider')
    : L('模型', 'Model');
  const body = (list || []).map(function (m) {
    const name = kind === 'provider'
      ? '<span class="req-prov" title="' + esc(REQ_PROVIDER_TITLE) + '">' + esc(m.provider) + '</span>'
      : '<span class="mono req-model" title="' + esc(m.model) + '">' + esc(m.model) + '</span>';
    return '<tr>' +
      '<td>' + name + '</td>' +
      '<td class="num">' + Number(m.requests || 0).toLocaleString('en-US') + '</td>' +
      '<td class="num req-cost">' + reqMoney(m.cost) + '</td>' +
      '<td class="num" title="' + Number(m.tokens || 0).toLocaleString('en-US') + '">' + reqTok(m.tokens) + '</td>' +
      '<td class="num" title="' + L('会话日志只含已完成请求，无法统计失败率', 'Request logs only contain completed requests; failure rate is unavailable') + '">' +
        (m.success_rate === null || m.success_rate === undefined ? '<span class="is-nil">—</span>' : reqHit(m.success_rate)) + '</td>' +
      '<td class="num">' + (m.speed === null || m.speed === undefined ? '<span class="is-nil">—</span>' : '≈' + reqSpeed(m.speed)) + '</td>' +
      '<td class="num">' + (m.first_median_ms === null || m.first_median_ms === undefined ? '<span class="is-nil">—</span>' : '≈' + reqSecs(m.first_median_ms)) + '</td>' +
      '</tr>';
  }).join('') || '<tr><td colspan="7" class="req-empty">' + L('没有数据', 'No data') + '</td></tr>';
  return '<div class="card req-card"><div class="table-wrap"><table class="req-table"><thead><tr>' +
    '<th>' + nameTh + '</th>' +
    '<th class="num">' + L('请求数', 'Requests') + ' ↓</th>' +
    '<th class="num">' + L('成本', 'Cost') + '</th>' +
    '<th class="num">' + L('Tokens', 'Tokens') + '</th>' +
    '<th class="num">' + L('成功率', 'Success rate') + '</th>' +
    '<th class="num">' + L('速度', 'Speed') + '</th>' +
    '<th class="num">' + L('首字', 'TTFT') + '</th>' +
    '</tr></thead><tbody>' + body + '</tbody></table></div></div>';
}
function reqOpenDetail(i) {
  const r = ((REQ.data || {}).rows || [])[i];
  if (!r) return;
  REQ.detail = r; document.body.style.overflow = 'hidden'; renderRequests();
  const drawer = document.querySelector('.req-drawer');
  if (drawer) drawer.focus();
}
function reqCloseDetail() {
  REQ.detail = null; document.body.style.overflow = ''; renderRequests();
}
function reqOpenConvFromDetail() {
  const conv = REQ.detail && REQ.detail.conv;
  reqCloseDetail();
  if (conv) openConversation(conv);
}
function reqDetailRow(label, value, cls) {
  return '<div class="req-drow"><dt>' + label + '</dt><dd' + (cls ? ' class="' + cls + '"' : '') + '>' + value + '</dd></div>';
}
function reqDetailHtml(r) {
  const money = function (v) { return v === null || v === undefined ? '—' : '$' + Number(v).toFixed(4); };
  const num = function (v) { return Number(v || 0).toLocaleString('en-US'); };
  const basic = [
    reqDetailRow(L('时间', 'Time'), esc(reqFullTime(r.ts))),
    reqDetailRow(L('应用', 'App'), 'Antigravity'),
    reqDetailRow(L('供应商', 'Provider'), REQ_PROVIDER),
    reqDetailRow(L('模型', 'Model'), esc(r.model || '—'), 'mono'),
  ];
  if (r.account) {
    basic.push(reqDetailRow(L('账号（估算）', 'Account (est.)'), esc(r.account) +
      ' <span class="req-help" title="' + esc(REQ_ACCT_BODY) + '">?</span>'));
  }
  if (r.request_model && r.request_model !== r.model) {
    basic.push(reqDetailRow(L('请求模型', 'Requested model'), esc(r.request_model), 'mono'));
  }
  basic.push(reqDetailRow(L('请求 ID', 'Request ID'), esc(r.request_id || '—'), 'mono req-id'));
  const tokens = [
    reqDetailRow(L('新增输入', 'New input'), num(r.input)),
    reqDetailRow(L('输出', 'Output'), num(r.output)),
    reqDetailRow(L('缓存命中', 'Cache hit'), num(r.cached)),
    reqDetailRow(L('缓存写入', 'Cache write'), num(r.cache_write)),
  ];
  const costs = [
    reqDetailRow(L('新增输入', 'New input'), money(r.input_cost)),
    reqDetailRow(L('输出', 'Output'), money(r.output_cost)),
    reqDetailRow(L('缓存命中', 'Cache hit'), money(r.read_cost)),
    reqDetailRow(L('缓存写入', 'Cache write'), money(r.write_cost)),
    reqDetailRow(L('合计', 'Total'), esc(reqMoney(r.cost)), 'strong'),
  ];
  let speedText = '—';
  if (r.speed !== null && r.speed !== undefined) speedText = '≈' + reqSpeed(r.speed);
  else if ((r.output || 0) < 200) speedText = L('输出不足 200 token，不估速', 'Under 200 output tokens, not estimated');
  const perf = [
    reqDetailRow(L('速度', 'Speed'), speedText),
    reqDetailRow(L('首字', 'TTFT'), r.first === null || r.first === undefined ? '—' : '≈' + reqSecs(r.first),
      r.first === null || r.first === undefined ? 'mono nil' : 'mono'),
    reqDetailRow(L('总耗时', 'Duration'), r.total === null || r.total === undefined ? '—' : '≈' + reqSecs(r.total),
      r.total === null || r.total === undefined ? 'mono nil' : 'mono'),
  ];
  const sec = function (title, rows) {
    return '<section class="req-dsec"><h3>' + title + '</h3><dl class="req-dlist">' + rows.join('') + '</dl></section>';
  };
  return '<div class="req-drawer-bg" onclick="reqCloseDetail()"></div>' +
    '<aside class="req-drawer" tabindex="-1" role="dialog" aria-modal="true">' +
      '<div class="req-drawer-head"><div><div class="req-drawer-t">' + L('请求详情', 'Request details') + '</div>' +
        '<div class="req-drawer-sub">' + esc(r.model || '') + ' · ' + esc(reqFullTime(r.ts)) + '</div></div>' +
        '<button class="req-x" onclick="reqCloseDetail()" aria-label="' + L('关闭', 'Close') + '">✕</button></div>' +
      '<div class="req-drawer-body">' +
        sec(L('基本信息', 'Basics'), basic) + sec(L('Tokens', 'Tokens'), tokens) +
        sec(L('成本', 'Cost'), costs) + sec(L('性能', 'Performance'), perf) +
      '</div>' +
      '<div class="req-drawer-foot">' +
        '<button class="req-btn" onclick="reqCloseDetail()">' + L('关闭', 'Close') + '</button>' +
        '<button class="req-btn req-btn-primary" onclick="reqOpenConvFromDetail()">' + L('打开会话', 'Open conversation') + '</button>' +
      '</div>' +
    '</aside>';
}
function toggleReqCols(ev) {
  if (ev) ev.stopPropagation();
  const menu = $('#reqColMenu');
  if (menu) menu.classList.toggle('open');
}
function closeReqCols() {
  const menu = $('#reqColMenu');
  if (menu) menu.classList.remove('open');
}
document.addEventListener('click', function () { closeReqCols(); });
document.addEventListener('keydown', function (ev) {
  if (ev.key === 'Escape') {
    if (REQ.detail) reqCloseDetail();
    closeReqCols();
  }
});
function reqColMenuHtml() {
  const labels = reqColLabels();
  return REQ_COLS.map(function (c) {
    const id = c[0], locked = id === 'time';
    return '<label class="req-colitem' + (locked ? ' locked' : '') + '">' +
      '<input type="checkbox" ' + (reqColVisible(id) ? 'checked' : '') + (locked ? ' disabled' : '') +
      ' onchange="setReqCol(\'' + id + '\',this.checked)"> <span>' + labels[id][0] + '</span></label>';
  }).join('');
}
function renderRequests() {
  reqSyncText();
  if (!REQ.cols) REQ.cols = reqColsLoad();
  const d = REQ.data || { rows: [], stats: {}, model_stats: [], provider_stats: [], pages: 1, total: 0, model_options: [] };
  const total = d.total || 0;
  const cols = reqVisibleCols();
  const modelOpts = (d.model_options || []).map(function (m) {
    return '<option value="' + esc(m.id) + '"' + (REQ.model === m.id ? ' selected' : '') + '>' + esc(m.label) + '</option>';
  }).join('');
  const rangeOpts = [[1, L('今天', 'Today')], [7, L('近 7 天', 'Last 7 days')], [30, L('近 30 天', 'Last 30 days')], [0, L('全部', 'All time')]]
    .map(function (x) {
      return '<option value="' + x[0] + '"' + (REQ.days === x[0] ? ' selected' : '') + '>' + x[1] + '</option>';
    }).join('');
  const statusOpts = '<option value="">' + L('全部状态码', 'All status codes') + '</option>' +
    '<option value="200"' + (String(REQ.status) === '200' ? ' selected' : '') + '>200</option>';
  const accountOpts = (d.account_options || []).map(function (a) {
    return '<option value="' + esc(a.email) + '"' + (REQ.account === a.email ? ' selected' : '') + '>' +
      esc(a.email) + ' (' + Number(a.count || 0).toLocaleString('en-US') + ')</option>';
  }).join('');
  const rangeLabel = REQ.days === 0 ? L('全部时间', 'all time') : L('近 ' + REQ.days + ' 天', 'last ' + REQ.days + ' days');
  const stats = d.stats || {};
  const speedTxt = stats.avg_speed ? '≈' + Math.round(stats.avg_speed) + 'tok/s' : '—';
  const tabs = '<div class="req-tabs">' +
    reqTab('logs', L('请求日志', 'Request Logs'), total) +
    reqTab('providers', L('供应商', 'Providers'), (d.provider_stats || []).length) +
    reqTab('models', L('模型', 'Models'), (d.model_stats || []).length) +
    '</div>';
  let body = '';
  if (REQ.tab === 'providers') {
    body = reqStatsTable('provider', d.provider_stats);
  } else if (REQ.tab === 'models') {
    body = reqStatsTable('model', d.model_stats);
  } else {
    body = '<div class="req-bar">' +
        '<div class="req-bar-filters">' +
          '<select class="req-sel" onchange="REQ.model=this.value;REQ.page=1;loadRequests()">' +
            '<option value="">' + L('全部模型', 'All models') + '</option>' + modelOpts + '</select>' +
          '<select class="req-sel" onchange="REQ.days=+this.value;REQ.page=1;loadRequests()">' + rangeOpts + '</select>' +
          '<select class="req-sel" onchange="REQ.status=this.value;REQ.page=1;loadRequests()">' + statusOpts + '</select>' +
          ((d.account_options || []).length
            ? '<select class="req-sel" onchange="REQ.account=this.value;REQ.page=1;loadRequests()">' +
                '<option value="">' + L('全部账号', 'All accounts') + '</option>' + accountOpts + '</select>'
            : '') +
        '</div>' +
        '<div class="req-bar-right">' +
          '<span class="req-sum">' + esc(L('窗口 ' + rangeLabel, 'window ' + rangeLabel)) + '</span>' +
          '<span class="req-sum"><b>' + speedTxt + '</b> ' + L('已估速度', 'est. speed') + '</span>' +
          '<span class="req-sum"><b>' + reqHit(stats.avg_hit) + '</b> ' + L('命中率', 'hit rate') + '</span>' +
          '<div class="req-colpick">' +
            '<button class="req-btn" onclick="toggleReqCols(event)" aria-haspopup="true">' +
              '<span class="req-colicons">☰</span>' + L('显示的列', 'Columns') + '</button>' +
            '<div class="req-colmenu" id="reqColMenu">' + reqColMenuHtml() + '</div>' +
          '</div>' +
          '<button class="req-btn req-btn-primary" onclick="loadRequests(REQ.page)">' + L('刷新', 'Refresh') + '</button>' +
        '</div>' +
      '</div>' +
      (d.skipped_files
        ? '<div class="req-warn">' + L(
            '有 ' + d.skipped_files + ' 个会话文件无法解析（agy 数据格式可能已变化），已跳过；其余数据正常。',
            d.skipped_files + ' conversation file(s) could not be parsed (the agy data format may have changed) and were skipped; other data is unaffected.') +
          ' ' + L('建议更新 agy-baton 后重试。', 'Update agy-baton and retry.') + '</div>'
        : '') +
      '<div class="card req-card"><div class="table-wrap ' + (REQ.detail ? 'has-drawer' : '') + '">' +
        '<table class="req-table"><thead><tr>' + reqThead(cols) + '</tr></thead>' +
        '<tbody>' + reqLogRows(d, cols) + '</tbody></table>' +
        reqPager(d) + '</div>' +
      '</div>';
  }
  const y = window.scrollY;
  $('#page-requests').innerHTML =
    '<div class="am-dash-head">' +
      '<div><h1 class="am-page-title">' + L('请求日志', 'Request Logs') + '</h1>' +
        '<div class="am-page-sub">' + L('逐请求账本 · 来自 agy 会话日志 · 一条模型请求一行',
          'Per-request ledger · from the agy session log · one row per model request') + '</div></div>' +
    '</div>' + tabs + body +
    (REQ.tab === 'logs' ? '<div class="req-note">' + esc(REQ_NOTE) + '</div>' : '') +
    (REQ.detail ? reqDetailHtml(REQ.detail) : '');
  window.scrollTo(0, y);
}

