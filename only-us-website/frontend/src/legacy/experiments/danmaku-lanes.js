const laneState = {
  lastUsed: [],
  cursor: 0,
};

const laneCount = () => (window.innerWidth <= 560 ? 5 : 7);

const laneTop = (lane) => {
  const base = window.innerWidth <= 560 ? 14 : 12;
  const step = window.innerWidth <= 560 ? 8 : 6.5;
  return base + lane * step + Math.random() * 1.8;
};

const pickLane = () => {
  const now = Date.now();
  const count = laneCount();
  for (let offset = 0; offset < count; offset += 1) {
    const lane = (laneState.cursor + offset) % count;
    if (!laneState.lastUsed[lane] || now - laneState.lastUsed[lane] > 1700) {
      laneState.cursor = (lane + 1) % count;
      laneState.lastUsed[lane] = now;
      return lane;
    }
  }
  const lane = laneState.cursor % count;
  laneState.cursor = (lane + 1) % count;
  laneState.lastUsed[lane] = now;
  return lane;
};

const danmakuDurationMs = (text = "") => {
  const length = Array.from(String(text || "").trim()).length;
  const mobile = window.innerWidth <= 560;
  const base = mobile ? 14500 : 12500;
  const perChar = mobile ? 260 : 210;
  return Math.min(30000, Math.max(base, base + length * perChar));
};

const prepareDanmakuNode = (node) => {
  if (!(node instanceof HTMLElement)) return;
  if (!node.matches(".quick-danmaku")) return;
  if (node.dataset.danmakuClone !== "1") {
    if (node.dataset.danmakuHandled === "1") return;
    const value = String(node.textContent || "").trim();
    const kindClass = [...node.classList].find((name) => name.startsWith("quick-danmaku-"));
    const kind = kindClass?.replace("quick-danmaku-", "") || "message";
    node.dataset.danmakuHandled = "1";
    node.dataset.danmakuClone = "1";
    node.dataset.laneReady = "1";
    node.style.display = "none";
    if (value) launchLaneDanmaku(value, kind);
    return;
  }
  if (!node.dataset.laneReady) {
    node.dataset.laneReady = "1";
    const durationMs = danmakuDurationMs(node.textContent);
    node.style.setProperty("--danmaku-top", `${laneTop(pickLane()).toFixed(1)}%`);
    node.style.setProperty("--danmaku-duration", `${(durationMs / 1000).toFixed(1)}s`);
    window.setTimeout(() => node.remove(), durationMs + 1400);
  }
};

const patchInsertion = () => {
  if (window.__loveDanmakuLanePatch) return;
  window.__loveDanmakuLanePatch = true;
  const originalAppend = Node.prototype.appendChild;
  const originalInsert = Node.prototype.insertBefore;
  Node.prototype.appendChild = function patchedAppend(child) {
    prepareDanmakuNode(child);
    return originalAppend.call(this, child);
  };
  Node.prototype.insertBefore = function patchedInsert(child, ref) {
    prepareDanmakuNode(child);
    return originalInsert.call(this, child, ref);
  };
};

const launchLaneDanmaku = (text, kind = "message") => {
  const value = String(text || "").trim();
  if (!value) return;
  const node = document.createElement("div");
  node.className = `quick-danmaku quick-danmaku-${kind}`;
  node.dataset.danmakuClone = "1";
  node.dataset.interactionId = `lane-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  node.setAttribute("role", "status");
  node.textContent = value;
  prepareDanmakuNode(node);
  document.body.appendChild(node);
};

const observeLaneDanmaku = () => {
  patchInsertion();
  document.querySelectorAll(".quick-danmaku").forEach(prepareDanmakuNode);
  const observer = new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes) {
        if (!(node instanceof HTMLElement)) continue;
        prepareDanmakuNode(node);
        node.querySelectorAll?.(".quick-danmaku").forEach(prepareDanmakuNode);
      }
    }
  });
  observer.observe(document.body, { childList: true, subtree: true });
  window.addEventListener("love-danmaku-request", (event) => {
    const detail = event.detail || {};
    launchLaneDanmaku(detail.text, detail.kind);
  });
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", observeLaneDanmaku, { once: true });
} else {
  observeLaneDanmaku();
}
