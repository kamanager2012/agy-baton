/* ============================== 弹窗 / 定时刷新 ============================== */
function showModal(html) {
  $('#modal-root').innerHTML = '<div class="overlay" onclick="if(event.target===this)closeModal()">' +
    '<div class="modal">' + html + '</div></div>';
}
function closeModal() { $('#modal-root').innerHTML = ''; }
setInterval(() => {
  if (document.hidden) return;
  // 请求日志/用量页不跟着心跳重绘：翻页和滚动位置不该被后台刷新打断
  refreshState(false, { keepPage: ROUTE === 'requests' || ROUTE === 'usage' }).catch(() => {});
}, 30000);
boot();
