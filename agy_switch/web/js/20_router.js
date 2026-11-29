/* ============================== 路由 ============================== */
function currentRoute() {
  let h = (location.hash || '#/dashboard').replace(/^#\/?/, '').split('?')[0];
  if (h === 'calls') h = 'requests';
  return ['dashboard', 'accounts', 'requests', 'usage', 'settings'].indexOf(h) >= 0 ? h : 'dashboard';
}
function showPage(page) {
  ROUTE = page;
  $$('.page').forEach(el => el.classList.toggle('active', el.id === 'page-' + page));
  $$('nav.tabs a').forEach(a => a.classList.toggle('active', a.dataset.page === page));
  window.scrollTo({ top: 0 });
  loadPage(page);
}
async function loadPage(page) {
  if (page === 'dashboard') await renderDashboard();
  else if (page === 'accounts') await renderAccounts();
  else if (page === 'requests') await loadRequests();
  else if (page === 'usage') await loadUsage();
  else if (page === 'settings') await renderSettings();
  const qv = location.hash.split('?')[1] || '';
  const cvm = /conv=([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/.exec(qv);
  if (cvm && !window.__convOpened) {
    window.__convOpened = 1;
    setTimeout(() => openConversation(cvm[1]), 300);
  }
}
async function boot() {
  try {
    STATE.data = await api('/api/state');
    syncLanguageFromState();
    renderShell();
    showPage(currentRoute());
    setTimeout(function () { autoCheckUpdate(); }, 2500);
  } catch (e) {
    $('#page-dashboard').innerHTML = '<div class="card">加载失败：' + esc(e.message) + '</div>';
  }
}
function renderShell() {
  const st = STATE.data;
  if (!st) return;
  $('#agyver').textContent = st.agy_version || '?';
  const rb = $('#restartBtn');
  if (rb) rb.classList.toggle('hidden', !st.running);
  if (rb && st.running) rb.textContent = '重启 agy 会话 (' + (st.running_count || 1) + ')';
}
window.addEventListener('hashchange', () => showPage(currentRoute()));
document.addEventListener('click', e => {
  const a = e.target.closest('a[data-page]');
  if (a) { e.preventDefault(); location.hash = '#/' + a.dataset.page; }
});

