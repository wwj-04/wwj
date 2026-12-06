const readSession = () => {
  try {
    const auth = JSON.parse(localStorage.getItem('loveUser') || 'null');
    const space = JSON.parse(localStorage.getItem('loveSpace') || 'null');
    if (!auth?.token || !space?.id) return null;
    return { auth, space };
  } catch {
    return null;
  }
};

const deviceName = () => /Android|iPhone|iPad|Mobile/i.test(navigator.userAgent) ? '手机' : '电脑';

const statusItem = (label, value, tone) => {
  const item = document.createElement('span');
  item.className = `notification-diagnostic-item is-${tone}`;
  item.innerHTML = '<i></i><small></small><b></b>';
  item.querySelector('small').textContent = label;
  item.querySelector('b').textContent = value;
  return item;
};

const inspectNotifications = async () => {
  const supported = 'Notification' in window && 'serviceWorker' in navigator && 'PushManager' in window;
  const permission = supported ? Notification.permission : 'unsupported';
  let serviceReady = false;
  let subscribed = false;

  try {
    const response = await fetch('/api/push/config', { cache: 'no-store' });
    const config = response.ok ? await response.json() : null;
    serviceReady = Boolean(config?.enabled && config?.public_key);
  } catch {
    serviceReady = false;
  }

  if (supported) {
    try {
      const registration = await navigator.serviceWorker.getRegistration();
      subscribed = Boolean(await registration?.pushManager?.getSubscription());
    } catch {
      subscribed = false;
    }
  }

  return { supported, permission, serviceReady, subscribed };
};

const renderDiagnostics = async (section) => {
  if (!section?.isConnected || section.dataset.loading === '1') return;
  section.dataset.loading = '1';
  const summary = section.querySelector('.notification-diagnostic-summary');
  const grid = section.querySelector('.notification-diagnostic-grid');
  summary.textContent = '检测中...';

  const state = await inspectNotifications();
  if (!section.isConnected) return;
  grid.replaceChildren();

  const permissionLabel = !state.supported
    ? '不支持'
    : state.permission === 'granted'
      ? '已允许'
      : state.permission === 'denied'
        ? '已关闭'
        : '未开启';
  const permissionTone = state.permission === 'granted' ? 'ok' : state.permission === 'denied' ? 'bad' : 'warn';
  const pushLabel = state.subscribed ? '已订阅' : state.serviceReady ? '未订阅' : '服务异常';
  const pushTone = state.subscribed ? 'ok' : state.serviceReady ? 'warn' : 'bad';

  grid.append(
    statusItem('系统权限', permissionLabel, permissionTone),
    statusItem('消息推送', pushLabel, pushTone),
    statusItem('当前设备', deviceName(), 'neutral'),
    statusItem('网络', navigator.onLine ? '已连接' : '已断开', navigator.onLine ? 'ok' : 'bad'),
  );

  const ready = state.permission === 'granted' && state.subscribed && state.serviceReady;
  summary.textContent = ready ? '通知正常' : state.permission === 'denied' ? '需在系统设置中开启' : '需要开通或修复';
  summary.className = `notification-diagnostic-summary is-${ready ? 'ok' : 'warn'}`;
  section.dataset.loading = '0';
};

const sendTestNotification = async (section) => {
  const result = section.querySelector('.notification-diagnostic-result');
  const button = section.querySelector('.notification-test-button');
  const session = readSession();
  if (!session) return;

  const state = await inspectNotifications();
  if (state.permission !== 'granted' || !state.subscribed) {
    result.textContent = '请先点上方的“开通通知”';
    return;
  }

  button.disabled = true;
  result.textContent = '正在发送...';
  try {
    const response = await fetch('/api/push/test', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${session.auth.token}`,
        'X-Space-Id': String(session.space.id),
      },
    });
    result.textContent = response.ok ? '测试通知已发送' : '发送失败，请重新开通';
  } catch {
    result.textContent = '网络暂时没有连上';
  } finally {
    button.disabled = false;
    window.setTimeout(() => {
      if (result.isConnected) result.textContent = '';
    }, 4200);
  }
};

const createDiagnostics = (form) => {
  if (form.querySelector('.notification-diagnostics')) return;
  const section = document.createElement('section');
  section.className = 'notification-diagnostics';
  section.innerHTML = `
    <div class="notification-diagnostic-head">
      <b>通知检测</b>
      <span class="notification-diagnostic-summary">等待检测</span>
    </div>
    <div class="notification-diagnostic-grid"></div>
    <div class="notification-diagnostic-actions">
      <small class="notification-diagnostic-result" role="status"></small>
      <button class="notification-recheck-button" type="button">重新检测</button>
      <button class="notification-test-button" type="button">测试通知</button>
    </div>
  `;
  section.querySelector('.notification-recheck-button').addEventListener('click', () => renderDiagnostics(section));
  section.querySelector('.notification-test-button').addEventListener('click', () => sendTestNotification(section));
  form.querySelector('.space-profile-actions')?.after(section);
  renderDiagnostics(section);
};

const scan = (root = document) => root.querySelectorAll?.('.space-profile-modal').forEach(createDiagnostics);

scan();
new MutationObserver((mutations) => {
  for (const mutation of mutations) {
    for (const node of mutation.addedNodes) {
      if (!(node instanceof HTMLElement)) continue;
      if (node.matches('.space-profile-modal')) createDiagnostics(node);
      else scan(node);
    }
  }
}).observe(document.body, { childList: true, subtree: true });

document.addEventListener('click', (event) => {
  if (!event.target.closest?.('.space-profile-modal .notify-toggle')) return;
  window.setTimeout(() => document.querySelectorAll('.notification-diagnostics').forEach(renderDiagnostics), 1200);
  window.setTimeout(() => document.querySelectorAll('.notification-diagnostics').forEach(renderDiagnostics), 4200);
}, true);

for (const eventName of ['online', 'offline', 'focus']) {
  window.addEventListener(eventName, () => document.querySelectorAll('.notification-diagnostics').forEach(renderDiagnostics));
}
