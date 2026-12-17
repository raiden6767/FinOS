(() => {
  const toggle = document.querySelector('#desktop-alerts');
  const status = document.querySelector('#desktop-status');
  const notice = document.currentScript.dataset.notice;
  if (toggle) toggle.addEventListener('change', async () => {
    status.textContent = '';
    if (!toggle.checked) return;
    try {
      if ('Notification' in window && await Notification.requestPermission() === 'granted') return;
    } catch {}
    toggle.checked = false;
    status.textContent = 'Desktop permission unavailable. In-app alerts still work.';
  });
  if (notice && 'Notification' in window && Notification.permission === 'granted') {
    try { new Notification('FinOS · Simulated prices', { body: notice }); } catch {}
  }
})();
