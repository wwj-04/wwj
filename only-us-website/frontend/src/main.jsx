import "./styles/index.css";
import "./app/api-request-coalescer.js";
import "./features/notifications/device-cleanup.js";
import "./features/backgrounds/cache.js";
import "./features/weather/bootstrap.js";
import "./app/accessibility.js";
import { loadFeaturesAfterLogin } from "./app/feature-registry.js";

const LEGACY_CORE_URL = "/legacy/app-main-v5.js";

function loadLegacyCore() {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[data-legacy-core="${LEGACY_CORE_URL}"]`);
    if (existing) {
      if (existing.dataset.loaded === "true") resolve();
      else existing.addEventListener("load", resolve, { once: true });
      return;
    }

    const script = document.createElement("script");
    script.type = "module";
    script.src = LEGACY_CORE_URL;
    script.dataset.legacyCore = LEGACY_CORE_URL;
    script.addEventListener("load", () => {
      script.dataset.loaded = "true";
      resolve();
    }, { once: true });
    script.addEventListener("error", () => reject(new Error("稳定核心加载失败")), { once: true });
    document.head.appendChild(script);
  });
}

async function startPublicApp() {
  await loadLegacyCore();
  loadFeaturesAfterLogin();
}

void startPublicApp().catch((error) => {
  console.error("网站核心加载失败", error);
  const root = document.getElementById("root");
  if (!root) return;
  root.innerHTML = `
    <div class="app-error">
      <h1>页面暂时没有打开</h1>
      <p>请检查网络后刷新重试。</p>
      <button type="button" data-reload-app>重新打开</button>
    </div>
  `;
  root.querySelector("[data-reload-app]")?.addEventListener("click", () => window.location.reload());
});
