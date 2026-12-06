const appFetch = window.fetch.bind(window);

const requestDetails = (input, init = {}) => {
  const request = input instanceof Request ? input : null;
  const url = new URL(request?.url || String(input), window.location.origin);
  const method = String(init.method || request?.method || 'GET').toUpperCase();
  const headers = new Headers(request?.headers || {});
  new Headers(init.headers || {}).forEach((value, key) => headers.set(key, value));
  return { url, method, headers };
};

const clearPushFlags = () => {
  for (let index = localStorage.length - 1; index >= 0; index -= 1) {
    const key = localStorage.key(index);
    if (key?.startsWith('lovePushEnabled')) localStorage.removeItem(key);
  }
};

const detachCurrentBrowserPush = async (authorization) => {
  if (!('serviceWorker' in navigator)) {
    clearPushFlags();
    return;
  }

  const registration = await navigator.serviceWorker.getRegistration();
  const subscription = await registration?.pushManager?.getSubscription();
  if (!subscription) {
    clearPushFlags();
    return;
  }

  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 4000);
  try {
    await appFetch('/api/push/unsubscribe', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: authorization,
      },
      body: JSON.stringify({ subscription: subscription.toJSON() }),
      signal: controller.signal,
    });
  } finally {
    window.clearTimeout(timeout);
    await subscription.unsubscribe().catch(() => false);
    clearPushFlags();
  }
};

window.fetch = async (input, init = {}) => {
  const details = requestDetails(input, init);
  const isLogout = details.method === 'POST'
    && details.url.origin === window.location.origin
    && details.url.pathname === '/api/logout';

  if (isLogout) {
    await detachCurrentBrowserPush(details.headers.get('Authorization') || '').catch(() => {});
  }

  return appFetch(input, init);
};
