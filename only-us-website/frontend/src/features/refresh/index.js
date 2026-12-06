const REFRESH_SELECTOR = ".top-refresh-button";
const REFRESH_MARKER = "love-manual-refresh-at";

let refreshInProgress = false;

function showRefreshToast(message, tone = "working") {
  document.querySelector(".refresh-feedback-toast")?.remove();

  const toast = document.createElement("div");
  toast.className = `refresh-feedback-toast is-${tone}`;
  toast.setAttribute("role", "status");
  toast.setAttribute("aria-live", "polite");
  toast.textContent = message;
  document.body.appendChild(toast);

  requestAnimationFrame(() => toast.classList.add("is-visible"));
  window.setTimeout(() => {
    toast.classList.remove("is-visible");
    window.setTimeout(() => toast.remove(), 220);
  }, tone === "complete" ? 1800 : 2400);
}

async function updateServiceWorker() {
  if (!("serviceWorker" in navigator)) return;

  const registrations = await navigator.serviceWorker.getRegistrations();
  await Promise.all(
    registrations.map((registration) => registration.update().catch(() => null)),
  );
}

function rememberRefresh() {
  try {
    sessionStorage.setItem(REFRESH_MARKER, String(Date.now()));
  } catch {
    // The page can still refresh when private browsing blocks storage.
  }
}

function showCompletedRefresh() {
  try {
    const refreshedAt = Number(sessionStorage.getItem(REFRESH_MARKER));
    if (!refreshedAt || Date.now() - refreshedAt > 15_000) return;
    sessionStorage.removeItem(REFRESH_MARKER);
    window.setTimeout(() => showRefreshToast("刷新完成", "complete"), 320);
  } catch {
    // No completion toast is needed when session storage is unavailable.
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest?.(REFRESH_SELECTOR);
  if (!button || refreshInProgress) return;

  refreshInProgress = true;
  button.classList.add("is-refreshing");
  button.setAttribute("aria-busy", "true");
  button.textContent = "刷新中";
  showRefreshToast("正在刷新小屋...", "working");
  rememberRefresh();

  const maximumWait = new Promise((resolve) => window.setTimeout(resolve, 700));
  Promise.race([updateServiceWorker().catch(() => null), maximumWait]).finally(() => {
    window.location.reload();
  });
});

showCompletedRefresh();
