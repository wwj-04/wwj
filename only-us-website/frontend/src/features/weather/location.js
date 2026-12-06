const LOCATION_REFRESH_MS = 30 * 60 * 1000;

function readSession() {
  try {
    const auth = JSON.parse(localStorage.getItem("loveUser") || "null");
    const space = JSON.parse(localStorage.getItem("loveSpace") || "null");
    if (!auth?.token || !auth?.user?.id || !space?.id) return null;
    return { auth, space };
  } catch {
    return null;
  }
}

const session = readSession();
const preferenceKey = session ? `loveWeatherLocation:${session.auth.user.id}:${session.space.id}` : "";
const dismissedKey = session ? `${preferenceKey}:dismissed` : "";
let locationStatus = null;
let locating = false;

function headers() {
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${session.auth.token}`,
    "X-Space-Id": String(session.space.id),
  };
}

async function request(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { ...headers(), ...options.headers } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "操作失败，请稍后再试");
  return data;
}

function locationErrorMessage(error) {
  if (!window.isSecureContext) return "浏览器只允许安全网站使用定位，请通过正式网站打开";
  if (error?.code === 1) return "你没有允许定位。可以到浏览器或手机设置里开启，也可以继续填写城市";
  if (error?.code === 2) return "暂时无法确定你的位置，请检查手机定位服务后重试";
  if (error?.code === 3) return "定位等待时间过长，请到开阔处或稍后重试";
  return error?.message || "定位失败，请稍后重试";
}

function setInlineStatus(message, isError = false) {
  document.querySelectorAll("[data-weather-location-message]").forEach((node) => {
    node.textContent = message;
    node.classList.toggle("is-error", isError);
  });
}

function renderControls() {
  document.querySelectorAll("[data-weather-location-control]").forEach((control) => {
    const enabled = Boolean(locationStatus?.enabled);
    control.querySelector("[data-weather-location-state]").textContent = enabled
      ? `已使用当前位置${locationStatus?.label ? ` · ${locationStatus.label}` : ""}`
      : locationStatus?.fallback_city
        ? `暂按“${locationStatus.fallback_city}”查询`
        : "尚未开启，天气可能无法显示";
    const primary = control.querySelector("[data-weather-location-enable]");
    primary.textContent = enabled ? "更新当前位置" : "使用当前位置";
    primary.disabled = locating;
    const stop = control.querySelector("[data-weather-location-stop]");
    stop.hidden = !enabled;
    stop.disabled = locating;
  });
}

function removeWeatherCache() {
  try {
    for (let index = localStorage.length - 1; index >= 0; index -= 1) {
      const key = localStorage.key(index);
      if (key?.startsWith("loveWeather30:")) localStorage.removeItem(key);
    }
  } catch {
    // Reload still triggers a fresh request in normal browser modes.
  }
}

function positionOnce() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("这个浏览器不支持定位，可以继续填写城市"));
      return;
    }
    navigator.geolocation.getCurrentPosition(resolve, reject, {
      enableHighAccuracy: false,
      timeout: 12000,
      maximumAge: 10 * 60 * 1000,
    });
  });
}

async function enableLocation({ silent = false } = {}) {
  if (locating || !session) return;
  locating = true;
  renderControls();
  if (!silent) setInlineStatus("正在获取你所在的大概位置...");
  try {
    const position = await positionOnce();
    locationStatus = await request("/api/weather/location", {
      method: "POST",
      body: JSON.stringify({
        latitude: position.coords.latitude,
        longitude: position.coords.longitude,
        accuracy_m: position.coords.accuracy || 0,
      }),
    });
    localStorage.setItem(preferenceKey, JSON.stringify({ updatedAt: Date.now() }));
    localStorage.removeItem(dismissedKey);
    removeWeatherCache();
    if (!silent) setInlineStatus("已更新，天气正在重新加载");
    window.setTimeout(() => window.location.reload(), silent ? 0 : 500);
  } catch (error) {
    if (!silent) setInlineStatus(locationErrorMessage(error), true);
  } finally {
    locating = false;
    renderControls();
  }
}

async function stopLocation() {
  if (locating || !session) return;
  locating = true;
  renderControls();
  setInlineStatus("正在停止使用定位...");
  try {
    locationStatus = await request("/api/weather/location", { method: "DELETE" });
    localStorage.removeItem(preferenceKey);
    localStorage.setItem(dismissedKey, "1");
    removeWeatherCache();
    setInlineStatus(locationStatus.fallback_city ? "已改回按城市查询" : "已停止使用定位");
    window.setTimeout(() => window.location.reload(), 450);
  } catch (error) {
    setInlineStatus(error.message, true);
  } finally {
    locating = false;
    renderControls();
  }
}

function addProfileControl(grid) {
  if (grid.querySelector("[data-weather-location-control]")) return;
  const originalLabel = grid.querySelector(":scope > label");
  const control = document.createElement("section");
  control.className = "weather-location-control";
  control.dataset.weatherLocationControl = "";
  control.innerHTML = `
    <div class="weather-location-heading">
      <span class="weather-location-pin" aria-hidden="true"></span>
      <div>
        <strong>天气位置</strong>
        <small data-weather-location-state>正在确认...</small>
      </div>
    </div>
    <div class="weather-location-actions">
      <button type="button" data-weather-location-enable>使用当前位置</button>
      <button class="ghost" type="button" data-weather-location-stop hidden>停止定位</button>
    </div>
    <small class="weather-location-message" data-weather-location-message role="status" aria-live="polite">只保存约 1 公里范围的大概位置，用于天气和距离</small>
  `;
  control.querySelector("[data-weather-location-enable]").addEventListener("click", () => enableLocation());
  control.querySelector("[data-weather-location-stop]").addEventListener("click", stopLocation);

  if (originalLabel) {
    const fallback = document.createElement("details");
    fallback.className = "weather-city-fallback";
    fallback.innerHTML = "<summary>定位用不了？填写城市</summary>";
    fallback.appendChild(originalLabel);
    control.appendChild(fallback);
  }
  grid.appendChild(control);
  renderControls();
}

function scan(root = document) {
  root.querySelectorAll?.(".space-profile-grid.location-only.own-city-only").forEach(addProfileControl);
}

function closeConsent() {
  document.querySelector(".weather-location-consent")?.remove();
}

function showConsent() {
  if (!session || locationStatus?.enabled || localStorage.getItem(dismissedKey) || !navigator.geolocation) return;
  if (document.querySelector(".weather-location-consent")) return;
  const overlay = document.createElement("div");
  overlay.className = "weather-location-consent";
  overlay.innerHTML = `
    <section role="dialog" aria-modal="true" aria-labelledby="weather-consent-title">
      <span class="weather-consent-icon" aria-hidden="true"></span>
      <div class="weather-consent-copy">
        <strong id="weather-consent-title">让天气更贴近你的位置</strong>
        <p>同意后，手机会询问定位权限。网站只保存约 1 公里范围的大概位置，用于天气和两人的距离。</p>
      </div>
      <div class="weather-consent-actions">
        <button class="ghost" type="button" data-weather-later>以后再说</button>
        <button type="button" data-weather-enable>使用当前位置</button>
      </div>
      <small data-weather-location-message role="status" aria-live="polite"></small>
    </section>
  `;
  overlay.querySelector("[data-weather-later]").addEventListener("click", () => {
    localStorage.setItem(dismissedKey, "1");
    closeConsent();
  });
  overlay.querySelector("[data-weather-enable]").addEventListener("click", () => enableLocation());
  document.body.appendChild(overlay);
}

async function refreshWhenAlreadyAllowed() {
  if (!locationStatus?.enabled || !navigator.permissions?.query) return;
  let preference = {};
  try {
    preference = JSON.parse(localStorage.getItem(preferenceKey) || "{}");
  } catch {
    preference = {};
  }
  if (Date.now() - Number(preference.updatedAt || 0) < LOCATION_REFRESH_MS) return;
  try {
    const permission = await navigator.permissions.query({ name: "geolocation" });
    if (permission.state === "granted") await enableLocation({ silent: true });
  } catch {
    // Safari versions without Permissions support will refresh only on a tap.
  }
}

async function start() {
  if (!session) return;
  try {
    locationStatus = await request("/api/weather/location");
  } catch {
    return;
  }
  scan();
  new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes) {
        if (node instanceof HTMLElement) scan(node.matches(".space-profile-grid") ? node.parentElement : node);
      }
    }
  }).observe(document.body, { childList: true, subtree: true });
  renderControls();
  window.setTimeout(showConsent, 900);
  void refreshWhenAlreadyAllowed();
}

void start();
