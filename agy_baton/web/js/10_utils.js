/* ============================== 基础工具 ============================== */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pct = x => (x === null || x === undefined) ? '—' : Math.round(x * 100) + '%';
// 安全嵌入内联事件：JS 单引号字符串转义 + HTML 属性转义，两层都要做。
// 攻击者可控的 account.id / 会话 id 不能再直接拼进 onclick 的单引号里。
function jsArg(value) {
  const s = String(value === null || value === undefined ? '' : value)
    .replace(/\\/g, '\\\\')
    .replace(/'/g, "\\'")
    .replace(/\r/g, '\\r')
    .replace(/\n/g, '\\n')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029');
  return "'" + esc(s) + "'";
}
// POSIX shell 单引号参数；复制命令时不再直接拼邮箱/会话 ID。
function shQuote(value) {
  const s = String(value === null || value === undefined ? '' : value);
  return "'" + s.replace(/'/g, "'\\''") + "'";
}
const pct1 = x => (x === null || x === undefined) ? '—' : (Math.round(x * 1000) / 10) + '%';
const cls = x => (x === null || x === undefined) ? '' : (x >= 0.5 ? '' : x >= 0.2 ? 'mid' : 'low');

let UI_LANG = 'zh';
try { UI_LANG = localStorage.getItem('agy_language') || 'zh'; } catch (e) {}
const EN_TEXT = {
  'agy-baton · 账号接力': 'agy-baton · Account Relay',
  '仪表盘': 'Dashboard', '账号': 'Accounts', '请求日志': 'Request Logs',
  '选择账号': 'Select account', '全选账号': 'Select all accounts',
  '用量统计': 'Usage', '设置': 'Settings', '浅色': 'Light', '深色': 'Dark',
  '切换明暗主题': 'Toggle light/dark theme', '重启 agy 会话': 'Restart agy sessions',
  '你好，': 'Hello, ', '用户': 'User', '添加账号': 'Add account', '刷新配额': 'Refresh quotas',
  '个账号': ' accounts', '未知': 'Unknown', '综合加权': 'Weighted', '5H 滚动': '5H rolling',
  '7 天周配额': '7-day weekly quota', '周配额': 'Weekly quota',
  '5H / 周配额': '5H / Weekly quota', '停用': 'Disabled',
  '暂无模型额度数据': 'No model quota data', '无冷却 / 无熔断': 'No cooldown / no circuit breaker',
  '刷新所有': 'Refresh all', '导出': 'Export', '检测资格': 'Check eligibility',
  '更多操作': 'More actions', '导出账号…': 'Export accounts…', '按订阅档位筛选': 'Filter by subscription tier',
  '智能选号': 'Smart pick', '账号生态健康': 'Account ecosystem health',
  '账号总数': 'Total accounts', '正常': 'Healthy', '额度紧张 (<20%)': 'Low quota (<20%)',
  '停用/未知': 'Disabled/unknown', '无权限': 'No access', '可用账号': 'Available accounts',
  '健康可用率': 'Healthy availability', '资产率': 'Asset rate',
  '可用账号综合加权': 'Weighted available quota', '风控': 'Risk control',
  '需处理风控 / 重新登录': 'Risk review / re-login required',
  '冷却 · 熔断': 'Cooldown · Circuit breaker', '5H 冷却 / 周额度耗尽': '5H cooldown / weekly quota exhausted',
  '当前账号': 'Current account', '未检测到 agy 登录凭据': 'No agy credentials detected',
  '最佳账号推荐': 'Best account recommendations', '用于 Gemini': 'For Gemini',
  '用于 Claude': 'For Claude', '一键切换最佳': 'Switch to best', '已跳过': 'Skipped',
  '查看所有账号': 'View all accounts', '导出账号数据': 'Export account data',
  '对话续接': 'Conversation resume', '切号不丢历史': 'Switch without losing history',
  'agy 本地会话库': 'Local agy conversation store', '阅读': 'Read',
  '开新会话': 'New session', '复制命令': 'Copy command', '查看全部对话': 'View all conversations',
  '切换账号后运行': 'After switching, run',
  '即可在新账号下继续同一段对话；历史不随账号变化。': 'to continue the same conversation under the new account. History is account-independent.',
  '列表': 'List', '卡片': 'Grid', '全部': 'All',
  '导出账号凭据 JSON（可用于备份/迁移）': 'Export account credentials JSON (for backup/migration)',
  '重新拉取 loadCodeAssist，判定哪些账号 agy 可用（不刷额度、不做推理）': 'Re-check loadCodeAssist to determine agy eligibility (no quota refresh or inference)',
  '按当前额度挑余量最高的可用账号并切换': 'Switch to the available account with the most quota',
  '无': 'None', '账号详情': 'Account details', '刷新此账号额度': 'Refresh quota',
  '停用此账号（不再参与推荐）': 'Disable account (exclude from recommendations)',
  '切换': 'Switch', '切换到此账号': 'Switch to this account', '复制切号命令': 'Copy switch command',
  '上移': 'Move up', '下移': 'Move down', '删除账号': 'Delete account',
  '显示第 ': 'Showing ', ' 到 ': ' to ', ' 条，共 ': ' records, total ', ' 条': ' records', '共 ': 'Total ',
  '可用': 'Available', '低配额': 'Low quota', '异常': 'Issues', '模型': 'Models', '池': 'Pools',
  '导出所选': 'Export selected',
  '删除所选': 'Delete selected', '取消': 'Cancel', '刷新所选': 'Refresh selected',
  '显示第': 'Showing ', '条': ' records', '已筛选': 'filtered',
  '没有符合条件的账号': 'No accounts match the filters', '清除筛选': 'Clear filters',
  '暂无账号，先添加账号': 'No accounts yet. Add one first.', '账号详情': 'Account details',
  '刷新此账号额度': 'Refresh quota', '停用此账号': 'Disable account', '启用此账号': 'Enable account',
  '切换到此账号': 'Switch to this account', '复制切号命令': 'Copy switch command',
  '删除账号': 'Delete account', '当前使用中': 'In use', '上移': 'Move up', '下移': 'Move down',
  '额度刷新中': 'Refreshing quota…',
  '本周剩余额度 ≈': 'Remaining weekly quota ≈',
  '按订阅价折算，非官方计价': 'Estimated from subscription price; not official billing',
  '价格表': 'Price table', '备注与停用': 'Notes and disable', '自定义备注（如：工作号/备用）': 'Custom note (e.g. Work / Backup)',
  '需重新登录': 'Re-login required', '关闭': 'Close', '套餐': 'Plan', 'agy 资格': 'agy eligibility',
  '未检测（刷新额度后更新）': 'Not checked (refresh quota to update)', '凭据到期': 'Credential expiry',
  '后过期': ' remaining', '显示完整': 'Show full', '复制': 'Copy', '已保存': 'Saved',
  '最近调用': 'Last call', '额度拉取失败：': 'Quota fetch failed:',
  'refresh_token 已失效（Bad Request），需要重新登录': 'refresh_token is invalid (Bad Request); re-login required',
  '还没有额度数据，点「刷新额度」拉取': 'No quota data yet. Click Refresh quota to fetch.',
  '停用的账号不再参与「最佳账号推荐」；切换仍可用（手动指定）。':
    'Disabled accounts are excluded from recommendations; manual switching is still available.',
  '保存备注': 'Save note', '停用账号': 'Disable account', '取消停用': 'Enable account',
  '分组（如：工作 / 备用）': 'Group (e.g. Work / Backup)', '标签，逗号分隔': 'Tags, comma-separated',
  '保存分组/标签': 'Save group/tags', '切换并续接': 'Switch and resume',
  '切换并原地续接': 'Switch and resume in place', '仅切换': 'Switch only',
  '开新会话(本账号)': 'New session (this account)', '复制「切换并续接」命令': 'Copy switch and resume command',
  '重新授权登录': 'Re-authorize', '时间线': 'Timeline', '创建时间': 'Created',
  '授权时间': 'Authorized', '上次切换': 'Last switch', '上次刷新额度': 'Last quota refresh',
  '上次切换记录': 'Last switch record', '同步文件数': 'Synced files', '结束旧进程': 'Old processes stopped',
  '重启会话': 'Restarted sessions', '凭据核对': 'Credential verification', '一致': 'Consistent',
  '未核对': 'Not verified', '配额详情': 'Quota details', '默认': 'Default',
  '保存优先级': 'Save priority', '数字越小越优先：余量相差不到 10 个百分点时按优先级决胜。族级留空则跟随默认。':
    'Lower numbers have higher priority. Within a 10-point quota band, priority decides. Leave family priority blank to inherit the default.',
  '模型级额度': 'Model quotas', '有权限': 'available', '输入': 'Input', '缓存读': 'Cached read',
  '输出': 'Output', '思考': 'Reasoning', '命中': 'Hit', '估算': 'Est.', '项目': 'Project',
  '占比': 'Share', '模型性能': 'Model performance', '最近最多 200 条样本 · 估算': 'Last 200 samples · estimated',
  '样本': 'Samples', 'p50 耗时': 'p50 duration', '暂无性能样本': 'No performance samples',
  '请求级明细与失败排查在': 'Request-level details and failure troubleshooting are in',
  '每个账号的额度在': 'Account quotas are in', '今日 Token': 'Today Tokens',
  '缓存命中率': 'Cache hit rate', '估算成本': 'Est. cost', '缓存节省': 'Cache savings',
  '生成次数': 'Generations', '会话库逐次生成统计': 'From local conversation store',
  '按 API 单价': 'At API prices', '今日 $': 'Today $', '生成': 'Runs', '峰值': 'Peak',
  '今日': 'Today', '24 小时': '24 hours', '概览': 'Overview', '明细': 'Details',
  '按天': 'By day', '按公开 API 价估算': 'Estimated at public API prices',
  '来自 agy 会话库 gen_metadata · 成本按公开 API 单价估算，订阅账号实际不按 token 计费':
    'From agy conversation-store gen_metadata · Cost is estimated at public API prices; subscription accounts are not billed per token',
  'token 用量来自 agy 会话库 conversations/*.db 的 gen_metadata（protobuf 逆向解析）；成本按公开 API 单价估算，订阅账号实际不按 token 计费。':
    'Token usage comes from gen_metadata in agy conversation-store conversations/*.db files (protobuf reverse parsing); costs are estimated at public API prices, while subscription accounts are not billed per token.',
  '成本 · ': 'Cost · ', ' 次 · $': ' · $', '缓存读按更低价计 · 命中 ': 'Cached reads use the lower rate · Hit ',
  ' 天合计 $': ' days total $', '0 时': '00:00', '6 时': '06:00', '12 时': '12:00',
  '18 时': '18:00', '23 时': '23:00', '暂无模型数据': 'No model data',
  '合计': 'Total', '按小时': 'By hour', '按日': 'By day', '按月': 'By month',
  '24 小时分布': '24-hour distribution', '全部模型': 'All models', '少': 'Less', '多': 'More',
  '首次统计约 1 秒，之后走磁盘缓存': 'First scan ~1s, then disk cache', '近': 'Last ',
  '天': ' days', '个小时': ' hours', '活跃点阵': 'Activity matrix',
  '13 周活跃点阵': '13-week activity matrix', '活跃': 'active',
  '模型生态占比': 'Model mix', 'Top 5 · 按 token': 'Top 5 · by token',
  '分模型 Token 吞吐': 'Per-model token throughput', '当前区间过长': 'Current range is too long',
  '切到近 7 / 30 天查看': 'Switch to 7/30 days', '加载中…': 'Loading…',
  '加载失败': 'Load failed', '重试': 'Retry', '没有请求日志': 'No request records',
  '正在加载请求日志…': 'Loading request log…', '正在加载用量统计…': 'Loading usage…',
  '来自 agy 运行日志 · 账号按日志里的登录身份归属 · 日志 ':
    'From agy runtime logs · Accounts attributed by login identity · Logs ',
  '今日调用': "Today's calls", '最近一次': 'Last', '失败调用': 'Failed calls',
  '会话': 'sessions', '天调用': ' days calls', '失败': 'Failed',
  '时间': 'Time', '类型': 'Type', '状态': 'Status',
  '无失败': 'No failures', '成功率': 'Success rate', '生成失败': 'Failed generations',
  '全部账号': 'All accounts', '全部调用': 'All calls', '模型生成': 'Model generation',
  '鉴权/模型列表等': 'Auth/model list etc', '仅看失败': 'Failures only', '今天': 'Today',
  '每页': ' per page', '刷新': 'Refresh', '本页': 'Page', '日志': 'logs', '份': ' files',
  '首页': 'First', '上一页': 'Previous', '下一页': 'Next', '末页': 'Last', '跳转': 'Jump',
  '第 ': 'Page ', ' 页 · 共 ': ' of ', ' 条': ' records', '页': 'Page',
  '数据来源：': 'Data source: ', '数据来源': 'Data source',
  '账号按该日志里的登录身份归属': 'Accounts are attributed by the login identity in each log',
  '修改即时保存 · 只有「关于」与版本信息是只读的': 'Changes save instantly. Only About and version information are read-only.',
  '通用': 'General', '高级': 'Advanced', '关于': 'About', '运行环境': 'Runtime environment',
  '只读': 'Read-only', 'agy 版本': 'agy version', 'agy-baton 版本': 'agy-baton version',
  '关于 agy-baton': 'About agy-baton',
  '建议更新 agy-baton 后重试。': 'Update agy-baton and retry.',
  '粘贴 agy-baton 全状态导出文件，可恢复备注、优先级、停用状态、顺序、设置与当前账号。':
    'Paste an agy-baton full-state export to restore notes, priority, disabled state, order, settings, and active account.',
  '界面与 CLI 默认语言': 'Interface and CLI default language',
  'Antigravity CLI 主程序版本': 'Antigravity CLI version',
  '本工具（精简版）版本': 'Lite version', '凭据存储': 'Credential storage',
  '文件': 'File', 'WSL 检测': 'WSL detected',
  'agy 的登录凭据所在位置': 'Where agy stores its login credentials', '当前登录': 'Current login',
  'agy 正在使用的账号': 'Account currently used by agy', '未登录': 'Not logged in',
  '当前凭据的令牌指纹': 'Fingerprint of the current credential', '运行中会话': 'Running sessions',
  '进程内缓存旧凭据，切换后需重启': 'Credentials are cached in-process; restart after switching',
  '调用日志': 'Call logs', '解析自 agy 运行日志': 'Parsed from agy runtime logs', '最近': 'Last',
  '维护操作': 'Maintenance', '刷新全部额度': 'Refresh all quotas',
  '重新向 Google 拉取 5h / 周配额': 'Fetch 5h/weekly quotas from Google again', '立即刷新': 'Refresh now',
  '系统通知': 'System notifications',
  '切号完成 / 配额不足 / 切换被旧会话撤销时弹 Windows 通知': 'Windows notifications for switches, low quota, and reverted switches',
  '原地重启：herdr/tmux 在同一个 pane 里续接；裸终端才开新窗口': 'Restart in place for herdr/tmux; bare terminals open a new window',
  '清空额度快照': 'Clear quota snapshots', '删除本地 quota_history.jsonl（用量趋势重置）': 'Delete local quota_history.jsonl (resets usage trends)',
  '清空': 'Clear', '重新扫描日志': 'Rescan logs', '重新扫描': 'Rescan', '重启': 'Restart',
  '清空解析缓存，重新统计请求日志': 'Clear parser cache and recount request logs',
  '账号设置': 'Account settings', '修改立即生效，无需保存': 'Changes apply immediately',
  '同步写入系统钥匙串': 'Sync to system keyring',
  '与 Antigravity-Manager 行为一致；WSL 下 agy 读文件，写钥匙串无副作用': 'Matches Antigravity-Manager; agy reads files under WSL, so keyring writes have no effect',
  '同时写 IDE / 语言服务兼容凭据': 'Write IDE/language-service compatible credentials',
  '切换后自动结束旧 agy 会话': 'End old agy sessions after switching',
  '让新账号立刻生效（会中断正在跑的会话）': 'Make the new account effective immediately (interrupts running sessions)',
  '额度耗尽自动切号': 'Auto-switch on quota exhaustion',
  '盯 agy 日志：429 时自动切到余量最多的号（只重启 tmux/herdr 会话）': 'Watch agy logs: on 429, switch to the account with most quota (restarts tmux/herdr only)',
  '额度阈值触发': 'Quota threshold trigger',
  '日志没等到 429 时，5H 额度低于阈值也自动切（与日志触发共用策略）': 'Also switch when 5H quota falls below the threshold before a 429 appears',
  '触发阈值': 'Trigger threshold', '5H 剩余低于此比例时触发；0% 表示完全耗尽': 'Trigger below this 5H remaining ratio; 0% means fully exhausted',
  '选号策略': 'Selection strategy', '最佳余量 / 账号优先级 / 按优先级轮换候选': 'Best quota / account priority / round-robin by priority',
  '最佳余量': 'Best quota', '优先级优先': 'Priority first', '优先级轮换': 'Priority round-robin',
  '冷却时间': 'Cooldown', '两次自动切换的最小间隔（秒）': 'Minimum seconds between auto-switches',
  '连续切换上限': 'Consecutive switch limit', '仍无额度时停止自动切号（次）': 'Stop after this many switches without quota',
  '仍无额度时停止自动切换（次）': 'Stop after this many switches without quota',
  '周额度保留': 'Weekly quota reserve', '候选账号周额度低于此比例时不切（%）': 'Skip candidates below this weekly quota ratio',
  '仅空闲时切换': 'Switch only when idle', 'agy 近期仍有日志输出时等待，避免中断当前回合': 'Wait for recent agy output to finish to avoid interrupting the current turn',
  '空闲判定窗口': 'Idle detection window', '最近多少秒没有 agy 日志输出才算空闲（秒）': 'Seconds without agy log output before considered idle',
  '账号库': 'Account library', '账号数量': 'Account count', '已收进本地账号库的账号': 'Accounts stored in the local library',
  '当前活跃账号': 'Active account', '切换/登录时记录的活跃账号': 'Active account recorded on switch/login',
  '导出账号库': 'Export account library', '导出 JSON（含凭据，注意保管）': 'Export JSON (contains credentials; keep safe)',
  '后台服务与对话': 'Background services and conversations', 'agy 的账号缓存 / 重启边界': 'agy credential cache / restart boundary',
  'remote-control 守护进程': 'remote-control daemon', '个': ' ',
  'stop + start remote-control daemon，让它重新读取当前凭据': 'stop + start remote-control daemon so it reloads current credentials',
  '检查于': 'Checked at', '未运行': 'Not running', '运行中': 'Running', '当前 agy 会话': 'Current agy sessions',
  '每个会话在进程内缓存旧账号': 'Each session caches its account in memory', '重启 agy 后台守护进程': 'Restart agy background daemon',
  '一条命令切换并续接': 'Switch and resume with one command',
  '切号 → 当前终端直接续接最近对话（不再结束任何会话）': 'Switch account → resume the latest conversation in the current terminal (no sessions ended)',
  'tmux 模式': 'tmux mode', '把 agy 跑进 tmux 后，切号 + --restart 在同一窗口重启并续接': 'After running agy in tmux, switch + --restart restarts and resumes in the same window',
  '列出本地对话': 'List local conversations', '查看 conversation_summaries.db 里的历史会话与完整 ID': 'View history and full IDs from conversation_summaries.db',
  '查看对话': 'View conversations', '并行实例': 'Parallel instances', '独立登录与历史，共享 MCP / Skills': 'Isolated login/history, shared MCP/Skills',
  '正在加载并行实例…': 'Loading parallel instances…',
  '还没有并行实例；可先用 CLI「agy-baton run <账号>」创建。': 'No parallel instances yet. Create one with `agy-baton run <account>`.',
  '常用命令': 'Common commands', '检查更新': 'Check for updates',
  '对比 git 远端最新 tag（不自动升级）': 'Compare the latest remote git tag (no auto-upgrade)', '检查': 'Check',
  '项目地址': 'Project URL', '打开': 'Open', '许可协议': 'License (non-OSI)',
  'CC BY-NC-SA 4.0（非 OSI 开源许可）': 'CC BY-NC-SA 4.0 (not an OSI open-source license)',
  '非商业 · 署名 · 相同方式共享': 'Non-commercial · Attribution · ShareAlike',
  '只保留切号与用量相关能力：':
    'Based on the REA reverse-engineering review, only account switching and usage-related capabilities are retained: ',
  '仪表盘 / 账号 / 请求日志 / 用量统计 / 设置': 'Dashboard / Accounts / Request Logs / Usage / Settings',
  '；反代（proxy）、中转站（apikey.fun）、User Tokens、安全风控等模块全部不移植。':
    '; proxy, relay (apikey.fun), User Tokens, risk-control, and similar modules are intentionally not ported.',
  '视觉与信息结构参考 Antigravity-Manager（CC BY-NC-SA 4.0）；本工具以 CC BY-NC-SA 4.0 发布，非商业使用。请求日志/用量统计改用本机 agy 日志、会话库与额度快照 —— agy 本地不记录 token 计数，所以统计维度是「逐条调用审计 + token 账本 + 额度消耗」。':
    'Visual design and information architecture reference Antigravity-Manager (CC BY-NC-SA 4.0); this tool is released under CC BY-NC-SA 4.0 for non-commercial use. Request Logs and Usage use local agy logs, the conversation store and quota snapshots instead; the statistics cover per-call audit, the token ledger, and quota consumption.',
  '精简版': 'Lite', 'GitHub（公开仓库）': 'GitHub (public repository)',
  '序号|邮箱': 'index|email',
  'agy 不可用': 'agy unavailable', '当前': 'Current',
  '近 7 天': '7d', '近 14 天': '14d', '近 30 天': '30d',
  '近 90 天': '90d', '近 180 天': '180d', '近 360 天': '360d',
  '按月 token': 'Monthly tokens', '按小时 token': 'Hourly tokens', '按日 token': 'Daily tokens',
  '语言': 'Language', '中文': '中文', 'English': 'English',
  '速切小窗': 'Mini switcher', '打开轻量速切小窗': 'Open compact quick-switcher',
  '完整面板': 'Full panel', '返回完整面板': 'Return to full panel',
  '排序：手动顺序': 'Sort: Manual order', '排序：综合余量': 'Sort: Overall quota',
  '排序：Gemini 余量': 'Sort: Gemini quota', '排序：Claude 余量': 'Sort: Claude quota',
  '排序：最近使用': 'Sort: Last used', '排序：邮箱 A-Z': 'Sort: Email A-Z',
  '手动顺序': 'Manual order', '综合余量': 'Overall quota',
  'Gemini 余量': 'Gemini quota', 'Claude 余量': 'Claude quota',
  '邮箱 A-Z': 'Email A-Z', '最后使用': 'Last used', '操作': 'Actions',
  '邮箱': 'Email', '从未使用': 'Never used', '恢复默认顺序': 'Reset sort',
  '显示全部': 'Show all', '分页显示': 'Paginate',
  '手动排序需先恢复默认顺序': 'Switch back to manual order to reorder',
  '点击按此列排序': 'Click to sort by this column',
  '当前排序：': 'Sorted by: ',
  '系统通知（Windows Toast / macOS 通知中心 / Linux notify-send）':
    'Desktop notifications (Windows Toast / macOS Notification Center / Linux notify-send)',
  '与 Antigravity-Manager 行为一致（macOS Keychain / Linux 钥匙串；WSL 下 agy 读文件）':
    'Matches Antigravity-Manager (macOS Keychain / Linux keyring; agy reads files under WSL)'
};
const EN_KEYS = Object.keys(EN_TEXT).sort((a, b) => b.length - a.length);
const ORIGINAL_TEXT = new WeakMap();
const ORIGINAL_ATTRS = new WeakMap();
function trText(value) {
  let text = String(value == null ? '' : value);
  if (UI_LANG !== 'en') return text;
  // 会话正文 / 长段落不走 UI 词表替换，避免把用户内容改坏。
  if (text.length > 240 || text.indexOf('\n') >= 0) return text;
  for (const key of EN_KEYS) {
    // 单字键（个/天/无/条）只允许整段精确命中；否则会把用户正文和
    // 动态数字串里的字符替换坏（例如“3 个账号”）。
    if (key.length < 2 && text !== key) continue;
    if (text.indexOf(key) < 0) continue;
    text = text.split(key).join(EN_TEXT[key]);
  }
  return text;
}
function trElement(el) {
  if (!el || el.nodeType !== 1) return;
  if (el.matches('script,style,code,pre,.mono,.em,.mt,.mc,[data-no-i18n]')) return;
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (node.parentElement && node.parentElement.closest('script,style,code,pre,.mono,.em,.mt,.mc,[data-no-i18n]')) continue;
    if (!ORIGINAL_TEXT.has(node)) ORIGINAL_TEXT.set(node, node.nodeValue);
    const original = ORIGINAL_TEXT.get(node);
    const translated = UI_LANG === 'en' ? trText(original) : original;
    if (translated !== node.nodeValue) node.nodeValue = translated;
  }
  for (const target of [el, ...Array.from(el.querySelectorAll('*'))]) {
    if (target.matches('script,style,code,pre,.mono,.em,.mt,.mc,[data-no-i18n]')) continue;
    let attrs = ORIGINAL_ATTRS.get(target);
    if (!attrs) { attrs = {}; ORIGINAL_ATTRS.set(target, attrs); }
    for (const attr of ['placeholder', 'title', 'aria-label', 'alt']) {
      if (!target.hasAttribute(attr)) continue;
      if (!(attr in attrs)) attrs[attr] = target.getAttribute(attr);
      const translated = UI_LANG === 'en' ? trText(attrs[attr]) : attrs[attr];
      if (translated !== target.getAttribute(attr)) target.setAttribute(attr, translated);
    }
  }
}
function applyLanguage(lang) {
  UI_LANG = lang === 'en' ? 'en' : 'zh';
  try { localStorage.setItem('agy_language', UI_LANG); } catch (e) {}
  document.documentElement.lang = UI_LANG === 'en' ? 'en' : 'zh-CN';
  document.title = UI_LANG === 'en' ? 'agy-baton · Antigravity Account Relay' : 'agy-baton · Antigravity 账号接力';
  trElement(document.body);
}
function syncLanguageFromState() {
  const lang = STATE.data && STATE.data.settings && STATE.data.settings.language;
  if (lang === 'en' || lang === 'zh') applyLanguage(lang);
}
async function setLanguage(lang) {
  applyLanguage(lang);
  try {
    const r = await postJSON('/api/settings', { language: lang });
    STATE.data.settings = r.settings;
    if (location.hash.includes('#/settings')) renderSettings();
  } catch (e) { toast('保存失败：' + e.message, true); }
}
const langObserver = new MutationObserver(records => {
  for (const record of records) {
    if (record.type === 'characterData' && record.target.parentElement) {
      trElement(record.target.parentElement);
      continue;
    }
    for (const node of record.addedNodes) {
      if (node.nodeType === 1) trElement(node);
      else if (node.nodeType === 3 && node.parentElement) trElement(node.parentElement);
    }
  }
});
document.addEventListener('DOMContentLoaded', () => {
  applyLanguage(UI_LANG);
  langObserver.observe(document.body, { childList: true, characterData: true, subtree: true });
});

let CONN_RETRY_TIMER = 0;
function showConnBanner(msg) {
  const el = $('#connBanner');
  if (!el) return;
  const text = $('#connBannerText');
  if (text) text.textContent = msg || L('与本地服务断开，正在重试…', 'Lost connection to the local service, retrying…');
  el.classList.remove('hide');
  if (!CONN_RETRY_TIMER) {
    CONN_RETRY_TIMER = setInterval(function () {
      if (!document.hidden) refreshState(false, { keepPage: true }).catch(function () {});
    }, 5000);
  }
}
function hideConnBanner() {
  const el = $('#connBanner');
  if (el) el.classList.add('hide');
  if (CONN_RETRY_TIMER) { clearInterval(CONN_RETRY_TIMER); CONN_RETRY_TIMER = 0; }
}
function retryConn() {
  hideConnBanner();
  refreshState(false, { keepPage: true }).catch(function () {});
}
window.addEventListener('error', function (ev) {
  const t = Date.now();
  if (window.__agyErrAt && t - window.__agyErrAt < 8000) return;
  window.__agyErrAt = t;
  try { toast(L('页面脚本异常：', 'Page script error: ') + (ev.message || 'unknown'), true); } catch (e) {}
});
window.addEventListener('unhandledrejection', function (ev) {
  const t = Date.now();
  if (window.__agyErrAt && t - window.__agyErrAt < 8000) return;
  window.__agyErrAt = t;
  const msg = (ev.reason && (ev.reason.message || ev.reason)) || 'unknown';
  try { toast(L('页面异步异常：', 'Unhandled page error: ') + msg, true); } catch (e) {}
});
async function api(path, opts) {
  opts = opts || {};
  const headers = new Headers(opts.headers || {});
  headers.set('X-Agy-Baton-Token', window.__AGY_TOKEN__ || '');
  let r;
  try {
    r = await fetch(path, Object.assign({}, opts, { headers: headers }));
  } catch (e) {
    showConnBanner();
    throw new Error(L('无法连接本地服务：', 'Cannot reach the local service: ') + e.message);
  }
  hideConnBanner();
  let j = null;
  try { j = await r.json(); } catch (e) { j = { error: '响应不是 JSON (HTTP ' + r.status + ')' }; }
  if (r.status === 401) {
    // 服务重启会换发页面令牌；旧窗口自动重载一次拿新令牌（15 秒内不重试，避免循环）
    let last = 0;
    try { last = Number(sessionStorage.getItem('agy_auth_reload') || 0); } catch (e) {}
    if (!last || Date.now() - last > 15000) {
      try { sessionStorage.setItem('agy_auth_reload', String(Date.now())); } catch (e) {}
      location.reload();
      throw new Error('会话令牌已更新，正在重新载入…');
    }
  }
  if (!r.ok || (j && j.error && j.ok === false)) throw new Error((j && j.error) || ('HTTP ' + r.status));
  return j;
}
function postJSON(path, body) {
  return api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                     body: JSON.stringify(body || {}) });
}
let toastTimer = 0;
function toast(msg, isErr) {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast show' + (isErr ? ' err' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = 'toast'; }, 3400);
}
function resetText(iso) {
  if (!iso) return '';
  const t = Date.parse(iso);
  if (!isFinite(t)) return '';
  const left = t - Date.now();
  if (left <= 0) return '即将重置';
  const m = Math.floor(left / 60000);
  if (m < 60) return m + ' 分钟后刷新';
  const h = Math.floor(m / 60), d = Math.floor(h / 24);
  if (d >= 1) return d + ' 天 ' + (h % 24) + ' 小时后刷新';
  return h + ' 小时 ' + (m % 60) + ' 分钟后刷新';
}
function resetCompact(iso) {
  if (!iso) return '';
  const t = Date.parse(iso);
  if (!isFinite(t)) return '';
  const left = t - Date.now();
  if (left <= 0) return '即将重置';
  const d = Math.floor(left / 86400000);
  const h = Math.floor(left % 86400000 / 3600000);
  const m = Math.floor(left % 3600000 / 60000);
  if (d) return d + 'd' + h + 'h';
  if (h) return h + 'h' + m + 'm';
  return Math.max(1, m) + 'm';
}
function barHTML(x) {
  if (x === null || x === undefined) return '<div class="bar"><i style="width:0%"></i></div>';
  return '<div class="bar"><i class="' + cls(x) + '" style="width:' + Math.max(2, Math.round(x * 100)) + '%"></i></div>';
}
function sparkline(points, w, h, color) {
  if (!points || points.length < 2) return '<span class="muted" style="font-size:11px">暂无快照</span>';
  w = w || 132; h = h || 30;
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs);
  const y0 = 0, y1 = Math.max.apply(null, ys.concat([0.05]));
  const px = x => (x1 === x0) ? 0 : 2 + (x - x0) / (x1 - x0) * (w - 4);
  const py = y => h - 2 - (y - y0) / (y1 - y0) * (h - 4);
  const pts = points.map(p => px(p[0]).toFixed(1) + ',' + py(p[1]).toFixed(1)).join(' ');
  return '<svg class="spark" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '">' +
    '<polyline fill="none" stroke="' + (color || '#5b8cff') + '" stroke-width="1.6" points="' + pts + '"/></svg>';
}
function statusOf(a) {
  if (a.ineligible_reason) return { cls: 'bad', text: '不可用' };
  if (a.expired) return { cls: 'bad', text: '凭据过期' };
  if (a.requires_reauth) return { cls: 'bad', text: '需重新登录' };
  if (a.disabled) return { cls: 'warn', text: '已停用' };
  const qerr = (a.quota || {}).error;
  if (qerr) return { cls: 'warn', text: '额度拉取失败' };
  const vals = (a.quota_flat || []).map(b => b.remaining).filter(v => v !== null && v !== undefined);
  if (!vals.length) return { cls: 'warn', text: '额度未知' };
  const min = Math.min.apply(null, vals);
  if (min !== null && min === 0) return { cls: 'warn', text: '部分额度用尽' };
  if (min !== null && min < 0.2) return { cls: 'warn', text: '额度紧张' };
  return { cls: 'info', text: '正常' };
}
function keyBuckets(a) {
  const want = ['gemini-5h', 'gemini-weekly', '3p-5h', '3p-weekly'];
  const out = [];
  for (const id of want) {
    const b = (a.quota_flat || []).find(x => x.id === id);
    if (b) out.push(b);
  }
  if (!out.length) out.push.apply(out, (a.quota_flat || []).slice(0, 3));
  return out;
}
/* ---- 组件（移植 Antigravity-Manager） ---- */
const ICONS = {
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  terminal: '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
  mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
  gauge: '<path d="M12 14l4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
  sparkles: '<path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M5 19h.01"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  check: '<path d="M4.5 12.5l5 5L20 6.5"/>',
  arrow: '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
  download: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 21h16"/>'
};
function go(page) { location.hash = '#/' + page; }
function icon(name) {
  return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
         'stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || '') + '</svg>';
}
function shortDisabled(reason) {
  const low = String(reason || '').toLowerCase();
  if (low.indexOf('weekly limit') >= 0 && low.indexOf('does not currently apply') >= 0)
    return '周额度用尽';
  return String(reason || '').slice(0, 28);
}
function shortGroupNote(desc) {
  const low = String(desc || '').toLowerCase();
  if (low.indexOf('argon') >= 0 && (low.indexOf('separate') >= 0 || low.indexOf('ultra') >= 0))
    return 'Argon 额度独立：Pro 单独计算，Ultra 并入 Gemini 大桶';
  return String(desc || '').slice(0, 90);
}
/* 额度口径：剩余 / 已用 可切换，选择记在 localStorage */
let QUOTA_MODE = 'remaining';
try { QUOTA_MODE = localStorage.getItem('agy_quota_mode') || 'remaining'; } catch (e) {}
// 深链接覆盖：#/usage?qmode=used
(function () {
  const mq = (location.hash.match(/qmode=(used|remaining)/) || [])[1];
  if (mq) { QUOTA_MODE = mq; try { localStorage.setItem('agy_quota_mode', mq); } catch (e) {} }
})();
function setQuotaMode(m) {
  QUOTA_MODE = (m === 'used') ? 'used' : 'remaining';
  try { localStorage.setItem('agy_quota_mode', QUOTA_MODE); } catch (e) {}
  loadPage(ROUTE || 'dashboard');
}
function quotaSeg(extra) {
  const on = QUOTA_MODE;
  return '<span class="seg" style="margin-left:auto' + (extra || '') + '">' +
    '<button class="' + (on === 'remaining' ? 'on' : '') + '" onclick="setQuotaMode(\'remaining\')">剩余</button>' +
    '<button class="' + (on === 'used' ? 'on' : '') + '" onclick="setQuotaMode(\'used\')">已用</button></span>';
}
/* 按当前口径折算 —— 颜色始终表示健康度（绿好红差），与口径无关 */
function qParts(remainingPct, usedPct) {
  const rem = (remainingPct === null || remainingPct === undefined) ? null : remainingPct;
  const used = (usedPct === null || usedPct === undefined)
    ? (rem === null ? null : 100 - rem) : usedPct;
  if (QUOTA_MODE === 'used') {
    if (used === null) return { pct: null, text: '已用 —', cls: 'gray', fill: 0 };
    return { pct: used, text: '已用 ' + used.toFixed(1) + '%',
             cls: used <= 50 ? 'emerald' : used <= 80 ? 'amber' : 'rose', fill: used };
  }
  if (rem === null) return { pct: null, text: '剩余 —', cls: 'gray', fill: 0 };
  return { pct: rem, text: '剩余 ' + rem.toFixed(1) + '%',
           cls: rem >= 50 ? 'emerald' : rem >= 20 ? 'amber' : 'rose', fill: rem };
}
function quotaColor(p) { return p == null ? 'gray' : p >= 50 ? 'emerald' : p >= 20 ? 'amber' : 'rose'; }
function quotaPill(label, remaining, reset, usedPct, windowMin, disabled, disabledReason, burnText) {
  // 复刻 AM GroupQuotaCard:22px 胶囊 + 底部 2.5px 强调进度线 + 名称/重置/百分比一行
  const win = windowMin ? (windowMin >= 10080 ? '周配额' : '5H') : '';
  const clean = String(label || '').replace(/\s*(5\s*小时|每周|5H|周配额)\s*$/, '').trim();
  if (disabled) {
    return '<div class="qpill off" title="' + esc(disabledReason || '当前不适用') + '">' +
      '<span class="qlab">' + esc(clean) + (win ? '<b>' + win + '</b>' : '') + '</span>' +
      '<span class="qtime">—</span>' +
      '<span class="qval">停用</span></div>';
  }
  const remPct = remaining == null ? null : Math.round(remaining * 100 * 10) / 10;
  const usedCalc = remPct == null ? null : Math.round((100 - remPct) * 10) / 10;
  const v = qParts(remPct, usedCalc);
  const c = v.cls;
  const cd = reset ? resetCompact(reset) : '';
  const soon = cd === '即将重置' || (cd && cd.endsWith('m') && !cd.includes('h') && !cd.includes('d'));
  const title = label + (remPct == null ? '：额度未知'
      : '：剩余 ' + remPct + '% · 已用 ' + usedCalc + '%')
    + (windowMin ? ' · 窗口 ' + (windowMin >= 10080 ? '每周' : windowMin / 60 + ' 小时') : '')
    + (reset ? ' · ' + new Date(Date.parse(reset)).toLocaleString() : '')
    + (burnText ? ' · 预计 ' + burnText + '后耗尽' : '');
  return '<div class="qpill" title="' + esc(title) + '">' +
    '<i class="qbar c-' + c + '" style="width:' + Math.max(0, Math.min(100, v.fill)) + '%"></i>' +
    '<span class="qlab"><span class="qdot c-' + c + '"></span>' + esc(clean) +
      (win ? '<b>' + win + '</b>' : '') + '</span>' +
    '<span class="qtime' + (soon ? ' soon' : '') + '">' + (cd ? 'R: ' + esc(cd) : '—') + '</span>' +
    '<span class="qval ' + c + '">' + (v.pct == null ? '—' : Math.round(v.pct) + '%') + '</span>' +
    '</div>';
}
function fmtWhen(ts) {
  if (!ts) return '—';
  const d = new Date(Number(ts) * 1000);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleString('zh-CN', { hour12: false });
}
function shortQuotaLabel(label) {
  const t = String(label || '');
  const fam = t.indexOf('Argon') >= 0 ? 'A' : (t.indexOf('Claude') >= 0 ? 'C' : (t.indexOf('Gemini') >= 0 ? 'G' : t.slice(0, 1)));
  const win = (t.indexOf('5 小时') >= 0 || t.indexOf('5H') >= 0) ? '5H' : (t.indexOf('每') >= 0 ? '周' : '');
  return fam + (win ? win : '');
}
function modelBlocks(a) {
  const ms = a.models_flat || [];
  if (!ms.length) {
    return '<div class="qnote">暂无模型级额度，点右上「刷新额度」后显示</div>';
  }
  const LIMIT = 8;
  const shown = ms.slice(0, LIMIT);
  const rest = ms.length - shown.length;
  return '<div class="fam">' + shown.map(m =>
    quotaPill(m.label, m.remaining, m.reset, null, null, false, null)).join('') +
    (rest > 0 ? '<div class="qnote">还有 ' + rest + ' 个模型（' + ms.length + ' 个有权限）</div>' : '') +
    '</div>';
}
function bucketRow(b) {
  // 族名已经显示在组标题里，胶囊里只留窗口名（5H / 周配额），避免「Gemini」重复两次
  const short = String(b.label || '').replace(/^\s*(Gemini|Claude\/GPT|Claude|GPT)\s+/i, '');
  return quotaPill(short, b.remaining, b.reset, b.used_pct, b.window_minutes,
                   b.disabled, b.disabled_reason, b.burn_text);
}
const FAMILY_ORDER = ['Gemini', 'Claude/GPT'];
const FAMILY_DOT = { 'Gemini': 'emerald', 'Claude/GPT': 'cyan', 'Claude / GPT': 'cyan' };
function familyGroups(a) {
  const q = (a && a.quota_flat) || [];
  const out = [];
  q.forEach(b => {
    const name = b.family || b.group || '其他';
    let g = out.find(x => x.name === name);
    if (!g) {
      g = { name, dot: FAMILY_DOT[name] || 'rose', items: [] };
      out.push(g);
    }
    g.items.push(b);
  });
  out.sort((x, y) => {
    const ix = FAMILY_ORDER.indexOf(x.name), iy = FAMILY_ORDER.indexOf(y.name);
    return (ix < 0 ? 9 : ix) - (iy < 0 ? 9 : iy);
  });
  return out;
}
function poolBars(a, opts) {
  // 账号页统一进度条：每个 fam（Gemini / Claude）都有 5H/周两条满宽进度条。
  // 卡片用两族标题 + 逐行满宽条；列表用 2x2 紧凑网格，避免表格行过高。
  const compact = !!(opts && opts.compact);
  const fams = familyGroups(a);
  if (!fams.length) return '';
  const bar = (f, b) => {
    const weekly = isWeeklyBucket(b);
    const p = (b.disabled || b.remaining == null) ? null : Math.round(b.remaining * 100);
    const cls = quotaColor(p);
    const cd = b.reset ? resetCompact(b.reset) : '';
    const label = weekly ? '周配额' : '5H';
    const val = b.disabled ? '停用' : (p == null ? '—' : p + '%');
    const name = compact
      ? '<span class="dotm ' + f.dot + '"></span><span class="pbn">' +
        esc(f.name.replace('/GPT', '')) + ' ' + label + '</span>'
      : '<span class="pbn">' + label + '</span>';
    return '<div class="pbar' + (compact ? ' pbcell' : '') + '"><div class="pbl">' + name +
      (cd ? '<span class="pbr">R: ' + esc(cd) + '</span>' : '') +
      '<b class="pbp ' + cls + '">' + val + '</b></div>' +
      '<div class="ptr"><i class="b-' + cls + '" style="width:' +
        (p == null ? 0 : Math.max(1.5, p)) + '%"></i></div></div>';
  };
  if (compact) {
    return '<div class="poolbars compact grid">' +
      fams.map(f => f.items.map(b => bar(f, b)).join('')).join('') + '</div>';
  }
  return '<div class="poolbars">' + fams.map(f => {
    return '<div class="pbfam"><span class="dotm ' + f.dot + '"></span>' +
      '<span class="pbfname">' + esc(famTitle(a, f.name)) + '</span></div>' +
      f.items.map(b => bar(f, b)).join('');
  }).join('') + '</div>';
}
function familyBlocks(a, opts) {
  const hideModels = !!(opts && opts.hideModels);
  return familyGroups(a).map(f => {
    const models = (f.items[0] && f.items[0].models) || [];
    const gdesc = (f.items[0] && f.items[0].group_description) || '';
    const sub = hideModels ? '' : (models.length ? models.join(', ') : (gdesc ? shortGroupNote(gdesc) : ''));
    return '<div class="fam"><div class="fl"><span class="dotm ' + f.dot + '"></span>' +
      esc(famTitle(a, f.name)) +
      (sub ? '<span class="fmodels">' + esc(sub) + '</span>' : '') + '</div>' +
      f.items.map(bucketRow).join('') + '</div>';
  }).join('');
}
/* Ultra 档位只有周额度、没有 5 小时窗口 —— 明确提示，避免误以为数据缺失 */
function quotaTierNote(a) {
  if (!a || a.quota_has_5h !== false) return '';
  const hasWeekly = (a.quota_flat || []).some(b => b.cadence === '周');
  if (!hasWeekly) return '';
  return '<div class="qnote">该档位按周额度计算，没有 5 小时窗口' +
    (a.quota_tier_kind === 'ultra' ? '（Ultra）' : '') + '</div>';
}
async function exportDownload(include) {
  try {
    const r = await api('/api/export?creds=' + (include ? '1' : '0'));
    const blob = new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'agy-baton-accounts-' + new Date().toISOString().slice(0, 10) + '.json';
    a.click();
    URL.revokeObjectURL(a.href);
    toast('已导出 ' + (r.accounts || []).length + ' 个账号' + (include ? '（含凭据）' : '（不含凭据）'));
  } catch (e) { toast('导出失败：' + e.message, true); }
}
function exportAccounts() {
  // 三态：取消不下载；只有明确选择后才请求导出。
  showModal('<h3>导出账号数据</h3>' +
    '<div style="line-height:1.7">' +
      '<p>“仅元数据”不含登录凭据，可安全分享。</p>' +
      '<p style="color:var(--amber)">“含凭据”包含 refresh token，等同账号密码，请只在可信设备保存。</p>' +
    '</div>' +
    '<div style="display:flex;gap:8px;justify-content:flex-end;margin-top:16px;flex-wrap:wrap">' +
      '<button class="am-btn-line" onclick="closeModal()">' + L('取消', 'Cancel') + '</button>' +
      '<button class="am-btn-line" onclick="closeModal();exportDownload(false)">' + L('仅元数据', 'Metadata only') + '</button>' +
      '<button class="am-btn-primary" onclick="closeModal();exportDownload(true)">' + L('含凭据', 'Include credentials') + '</button>' +
    '</div>');
}
function toggleTheme() {
  const cur = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
  document.documentElement.dataset.theme = cur;
  try { localStorage.setItem('agy_theme', cur); } catch (e) {}
  syncThemeBtn();
}
function syncThemeBtn() {
  const b = document.getElementById('themeBtn');
  if (!b) return;
  b.textContent = document.documentElement.dataset.theme === 'light' ? '深色' : '浅色';
}
document.addEventListener('DOMContentLoaded', syncThemeBtn);
function copySwitchCmd(email) {
  const cmd = 'agy-baton use ' + shQuote(email) + ' --restart -c';
  navigator.clipboard.writeText(cmd).then(
    () => toast('已复制：' + cmd),
    () => toast('复制失败：' + cmd)
  );
}
function shortAgyReason(a) {
  const code = String(a.agy_ineligible_code || '');
  if (code === 'UNSUPPORTED_LOCATION') return 'UNSUPPORTED_LOCATION · 账号所在地区不支持 Antigravity';
  if (code === 'VALIDATION_REQUIRED') return 'VALIDATION_REQUIRED · 需要先完成 Google 身份验证';
  return code || String(a.agy_ineligible_reason || '') || '未知原因';
}
function shortInelig(reason, code) {
  const r = String(reason || ''), c = String(code || '');
  if (c === 'VALIDATION_REQUIRED' || r.indexOf('VALIDATION_REQUIRED') >= 0)
    return '该 Google 账号需要先完成身份验证，验证后才能使用 Antigravity';
  if (c === 'SUBSCRIPTION_REQUIRED' || r.indexOf('SUBSCRIPTION_REQUIRED') >= 0)
    return '该账号没有有效的 Antigravity 订阅许可证（需要 Google AI Pro / Ultra 等付费档位）';
  if (c === 'UNSUPPORTED_LOCATION' || r.indexOf('UNSUPPORTED_LOCATION') >= 0)
    return 'Google 判定该账号所在地区不支持 Antigravity，切换会被拒绝';
  return r.length > 90 ? r.slice(0, 90) + '…' : r;
}
function verifyBtn(a) {
  if (!a.ineligible_url) return '';
  return '<button class="verbtn" onclick="openVerify(this)" data-url="' +
    esc(a.ineligible_url) + '" title="打开 Google 验证页面">去验证 ↗</button>';
}
function openVerify(btn) {
  const url = btn.dataset.url;
  if (!url) return;
  if (!/^https:\/\//i.test(url)) { toast('拒绝打开非 HTTPS 链接', true); return; }
  window.open(url, '_blank', 'noopener');
  toast('已打开 Google 验证页面，完成验证后点「刷新额度」');
}
function donutSVG(total, segs, label) {
  const size = 138, sw = 10, r = (size - sw) / 2, c = 2 * Math.PI * r;
  let acc = 0, out = '';
  if (total > 0) segs.forEach(sg => {
    if (sg.value <= 0) return;
    const frac = sg.value / total;
    out += '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="' + sg.color +
      '" stroke-width="' + sw + '" stroke-dasharray="' + (frac * c).toFixed(2) + ' ' + c.toFixed(2) +
      '" stroke-dashoffset="' + (-acc).toFixed(2) + '"/>';
    acc += frac * c;
  });
  return '<div class="donut" style="width:' + size + 'px;height:' + size + 'px">' +
    '<svg width="' + size + '" height="' + size + '" style="transform:rotate(-90deg)">' +
    '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="' + sw + '"/>' +
    out + '</svg>' +
    '<div class="center"><b>' + total + '</b><span>' + esc(label || '') + '</span></div></div>';
}
function statc(iconName, color, title, value, desc) {
  return '<div class="card statc"><div class="ico i-' + color + '">' + icon(iconName) + '</div>' +
    '<div class="stx"><div class="st-t">' + esc(title) + '</div>' +
    '<div class="st-v t-' + color + '">' + value + '</div>' +
    (desc ? '<div class="st-d">' + desc + '</div>' : '') + '</div></div>';
}
function avIndex(id) {
  let h = 0;
  String(id || '').split('').forEach(ch => { h = (h * 31 + ch.charCodeAt(0)) % 997; });
  return h % 6;
}
function avatarOf(a) {
  const ch = (a.email || a.id || '?').trim().charAt(0).toUpperCase();
  return '<div class="avatar av-' + avIndex(a.id || a.email) + '">' + esc(ch) + '</div>';
}
const STATE = { data: null, calls: null, usage: null };
let ROUTE = 'dashboard';
let accountFilter = 'all';
let accountView = 'grid';
let accountSort = 'default';
let accountSortAsc = false;
let accountPage = 1;
let accountShowAll = false;
const ACCOUNT_PAGE_SIZE = 12;
try { accountView = localStorage.getItem('agy_accounts_view') || 'grid'; } catch (e) {}
try {
  const savedSort = localStorage.getItem('agy_accounts_sort') || 'default';
  if (['default', 'overall', 'gemini', 'claude', 'recent', 'email'].indexOf(savedSort) >= 0) {
    accountSort = savedSort;
    const savedAsc = localStorage.getItem('agy_accounts_sort_asc');
    accountSortAsc = savedAsc !== null ? savedAsc === '1' : (savedSort === 'email');
  }
} catch (e) {}
function setView(v) { accountView = v; try { localStorage.setItem('agy_accounts_view', v); } catch (e) {} renderAccounts(); }

