self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.map((name) => caches.delete(name)));
    await clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (
    request.mode === "navigate" ||
    url.pathname.startsWith("/api/") ||
    url.pathname === "/love-sw.js" ||
    url.pathname === "/manifest.webmanifest"
  ) {
    event.respondWith(fetch(new Request(request, { cache: "no-store" })));
  }
});

self.addEventListener("push", (event) => {
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch {
    payload = {};
  }
  const title = payload.title || "Only us";
  const options = {
    body: payload.body || "有新的提醒",
    tag: payload.tag || "love-notice",
    data: { url: payload.url || "/" },
    renotify: true,
    silent: false,
    requireInteraction: false,
  };

  event.waitUntil((async () => {
    const windows = await clients.matchAll({ type: "window", includeUncontrolled: true });
    const hasVisibleWindow = windows.some((client) => client.visibilityState === "visible");
    if (hasVisibleWindow && payload.force_notification !== true) {
      windows.forEach((client) => client.postMessage({ type: "push", payload }));
      return;
    }
    await self.registration.showNotification(title, options);
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = event.notification.data?.url || "/";
  event.waitUntil((async () => {
    const windows = await clients.matchAll({ type: "window", includeUncontrolled: true });
    const existing = windows.find((client) => new URL(client.url).origin === self.location.origin);
    if (existing) {
      await existing.focus();
      return;
    }
    await clients.openWindow(url);
  })());
});
