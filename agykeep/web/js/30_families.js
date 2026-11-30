/* ============================== 族聚合 / 生态健康 ============================== */
const TIER_NAMES = { pro: 'Pro', ultra: 'Ultra', free: 'Free', enterprise: 'Enterprise' };
function tierKind(a) {
  const t = String((a && a.quota_tier_kind) || '').toLowerCase();
  if (['pro', 'ultra', 'free', 'enterprise'].indexOf(t) >= 0) return t;
  // 额度还没拉回来时先按套餐名兜底，避免筛选/徽标短暂全空
  const p = String((a && a.plan) || '').toLowerCase();
  if (p.indexOf('ultra') >= 0) return 'ultra';
  if (p.indexOf('enterprise') >= 0) return 'enterprise';
  if (p.indexOf('free') >= 0) return 'free';
  if (/\bpro\b/.test(p)) return 'pro';
  return '';
}
function tierOf(a) { return TIER_NAMES[tierKind(a)] || ''; }
function isAbnormal(a) {
  return !!(a && (a.ineligible_reason || a.requires_reauth || a.expired || a.agy_eligible === false));
}
function isWeeklyBucket(b) { return !!(b && (b.window_minutes >= 10080 || b.cadence === '周')); }
/* 族标题：从模型列表取版本号，对齐 AM 的「Gemini 4 / 3.8」「Claude 5.5 / GPT」 */
function famTitle(a, fam) {
  const models = ((famBuckets(a, fam)[0] || {}).models) || [];
  if (!models.length) return fam;
  if (fam === 'Gemini') {
    const vs = [];
    models.forEach(m => {
      const r = /Gemini\s+([0-9]+(?:\.[0-9]+)?)/i.exec(m);
      if (r && vs.indexOf(r[1]) < 0) vs.push(r[1]);
    });
    if (vs.length) return 'Gemini ' + vs.slice(0, 2).join(' / ');
  }
  if (fam === 'Claude/GPT') {
    const vs = [];
    models.forEach(m => {
      const r = /Claude\s+\w+\s+([0-9]+(?:\.[0-9]+)?)/i.exec(m);
      if (r && vs.indexOf(r[1]) < 0) vs.push(r[1]);
    });
    const hasGpt = models.some(m => /gpt/i.test(m));
    return 'Claude' + (vs.length ? ' ' + vs[0] : '') + (hasGpt ? ' / GPT' : '');
  }
  return fam;
}
function famBuckets(a, fam) {
  return ((a && a.quota_flat) || []).filter(b => (b.family || b.group) === fam);
}
/* 综合加权：周额度熔断直接判 0，否则取 5H 与周额度较小者（保守口径） */
function famWeighted(a, fam) {
  const bs = famBuckets(a, fam);
  const wk = bs.find(isWeeklyBucket), h5 = bs.find(b => !isWeeklyBucket(b));
  const w = wk && wk.remaining != null ? wk.remaining : null;
  const h = h5 && h5.remaining != null ? h5.remaining : null;
  if (w === 0) return 0;
  if (w == null && h == null) return null;
  if (w == null) return h;
  if (h == null) return w;
  return Math.min(h, w);
}
function famRow(b) {
  const weekly = isWeeklyBucket(b);
  const p = b.remaining == null ? null : Math.round(b.remaining * 100);
  const cls = quotaColor(p);
  const cd = b.reset ? resetCompact(b.reset) : '';
  return '<div class="frow">' +
    '<span class="fw">' + (weekly ? '周配额' : '5H') + '</span>' +
    '<span class="ftr"><i class="b-' + cls + '" style="width:' +
      (b.disabled || p == null ? 0 : Math.max(1.5, p)) + '%"></i></span>' +
    '<b class="fp ' + cls + '">' + (b.disabled ? '停用' : (p == null ? '—' : p + '%')) + '</b>' +
    '<span class="fr" title="' + esc(b.disabled_reason || '') + '">' +
      (b.disabled ? esc(shortDisabled(b.disabled_reason || '')) : (cd ? 'R: ' + esc(cd) : '')) + '</span>' +
    '</div>';
}
function famAgg(usable, fam) {
  const mean = xs => xs.length ? xs.reduce((x, y) => x + y, 0) / xs.length : null;
  const pick = weekly => usable.map(a => {
    const b = famBuckets(a, fam).find(x => isWeeklyBucket(x) === weekly);
    return b && b.remaining != null ? b.remaining : null;
  }).filter(v => v != null);
  const tripped = usable.filter(a => {
    const b = famBuckets(a, fam).find(isWeeklyBucket);
    return b && b.remaining === 0;
  }).length;
  const cooling = usable.filter(a => {
    const bs = famBuckets(a, fam), wk = bs.find(isWeeklyBucket), h5 = bs.find(b => !isWeeklyBucket(b));
    return h5 && h5.remaining === 0 && wk && wk.remaining > 0;
  }).length;
  const models = [];
  usable.forEach(a => famBuckets(a, fam).forEach(b => (b.models || []).forEach(m => {
    if (models.indexOf(m) < 0) models.push(m);
  })));
  return {
    h5: mean(pick(false)), weekly: mean(pick(true)),
    weighted: mean(usable.map(a => famWeighted(a, fam)).filter(v => v != null)),
    tripped: tripped, cooling: cooling, models: models
  };
}
function famBadge(v) {
  const en = UI_LANG === 'en';
  if (v == null) return [en ? 'Unknown' : '未知', 'tight'];
  if (v >= 0.5) return [en ? 'Sufficient' : '充足', 'sufficient'];
  if (v >= 0.2) return [en ? 'Tight' : '偏紧', 'tight'];
  if (v > 0) return [en ? 'Low' : '紧张', 'tight'];
  return [en ? 'Exhausted' : '熔断', 'empty'];
}
function ecoMetrics(accs, usable) {
  const total = accs.length, ok = usable.length;
  const risk = accs.filter(isAbnormal).length;
  const ws = usable.map(a => {
    const vs = ['Gemini', 'Claude/GPT'].map(f => famWeighted(a, f)).filter(v => v != null);
    return vs.length ? Math.min.apply(null, vs) : null;
  }).filter(v => v != null);
  return {
    total: total, ok: ok,
    rate: total ? ok / total : null,
    risk: risk,
    disabled: accs.filter(a => a.disabled).length,
    asset: ws.length ? ws.reduce((x, y) => x + y, 0) / ws.length : null
  };
}

