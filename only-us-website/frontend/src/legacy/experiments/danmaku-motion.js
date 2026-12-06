const danmakuQueue = [];
const queuedDanmakuIds = new Set();
let danmakuActive = false;

const danmakuDurationMs = (text = "") => {
  const length = Array.from(String(text || "").trim()).length;
  const mobile = window.innerWidth <= 560;
  const base = mobile ? 14500 : 12500;
  const perChar = mobile ? 260 : 210;
  return Math.min(30000, Math.max(base, base + length * perChar));
};

const showNextDanmaku = () => {
  if (danmakuActive || !danmakuQueue.length) return;
  const item = danmakuQueue.shift();
  danmakuActive = true;
  const node = document.createElement("div");
  node.className = `quick-danmaku quick-danmaku-${item.kind}`;
  node.dataset.danmakuClone = "1";
  node.dataset.interactionId = String(item.id);
  node.setAttribute("role", "status");
  node.textContent = item.text;
  const top = 11 + Math.random() * 43;
  const durationMs = danmakuDurationMs(item.text);
  node.style.setProperty("--danmaku-top", `${top.toFixed(1)}%`);
  node.style.setProperty("--danmaku-duration", `${(durationMs / 1000).toFixed(1)}s`);
  document.body.appendChild(node);
  window.setTimeout(() => {
    node.remove();
    queuedDanmakuIds.delete(String(item.id));
    danmakuActive = false;
    window.setTimeout(showNextDanmaku, 350);
  }, durationMs + 1400);
};

const launchDanmaku = (text, id = Date.now(), kind = "weather") => {
  const value = typeof text === "string" ? text.trim() : "";
  if (!value) return;
  const itemId = String(id);
  if (queuedDanmakuIds.has(itemId)) return;
  queuedDanmakuIds.add(itemId);
  danmakuQueue.push({ text: value, id: itemId, kind });
  showNextDanmaku();
};

const placeDanmaku = (node) => {
  if (!(node instanceof HTMLElement) || node.dataset.danmakuClone === "1") return;
  if (node.textContent?.includes("20 秒")) cooldownNoticeShown = true;
  const kindClass = [...node.classList].find((name) => name.startsWith("quick-danmaku-"));
  const kind = kindClass?.replace("quick-danmaku-", "") || "weather";
  const id = node.dataset.interactionId || `local-${Date.now()}-${Math.random()}`;
  node.style.display = "none";
  launchDanmaku(node.textContent, id, kind);
};

const storedSession = () => {
  try {
    const auth = JSON.parse(localStorage.getItem("loveUser") || "null");
    const space = JSON.parse(localStorage.getItem("loveSpace") || "null");
    if (!auth?.token || !auth?.user?.identity || !space?.id) return null;
    return { auth, space };
  } catch {
    return null;
  }
};

const seenKey = (session) =>
  `loveSeenDanmaku:${session.space.id}:${session.auth.user.id || session.auth.user.identity}`;

const markSeen = (session, id) => {
  const key = seenKey(session);
  const current = Number(localStorage.getItem(key) || 0);
  if (Number(id) > current) localStorage.setItem(key, String(id));
};

let quickCooldownUntil = 0;
let cooldownNoticeShown = false;

const guardQuickButtons = (event) => {
  const button = event.target.closest?.(".quick-action-button");
  if (!button) return;
  const now = Date.now();
  if (now < quickCooldownUntil) {
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
    if (!cooldownNoticeShown) {
      cooldownNoticeShown = true;
      launchDanmaku("先等 20 秒，再送下一条吧", `cooldown-${now}`, "notice");
    }
    return;
  }
  quickCooldownUntil = now + 20000;
  cooldownNoticeShown = false;
  window.setTimeout(() => {
    cooldownNoticeShown = false;
  }, 20000);
};

const replayLatestUnseen = async () => {
  const session = storedSession();
  if (!session) return;
  try {
    const response = await fetch("/api/interactions", {
      headers: {
        Authorization: `Bearer ${session.auth.token}`,
        "X-Space-Id": String(session.space.id),
      },
    });
    if (!response.ok) return;
    const items = await response.json();
    const lastSeen = Number(localStorage.getItem(seenKey(session)) || 0);
    const newestId = Math.max(0, ...items.map((item) => Number(item.id) || 0));
    const cutoff = Date.now() - 12 * 60 * 60 * 1000;
    const latest = items.find(
      (item) =>
        Number(item.id) > lastSeen &&
        item.to_identity === session.auth.user.identity &&
        new Date(item.timestamp).getTime() >= cutoff,
    );
    if (newestId) markSeen(session, newestId);
    if (latest) launchDanmaku(latest.ai_text, latest.id, latest.kind);
  } catch {
    // Opening the page should never be blocked by a missed danmaku replay.
  }
};

const observeDanmaku = () => {
  document.querySelectorAll(".quick-danmaku").forEach(placeDanmaku);
  const observer = new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      for (const added of mutation.addedNodes) {
        if (!(added instanceof HTMLElement)) continue;
        if (added.matches(".quick-danmaku")) placeDanmaku(added);
        added.querySelectorAll?.(".quick-danmaku").forEach(placeDanmaku);
      }
    }
  });
  observer.observe(document.body, { childList: true, subtree: true });
  document.addEventListener("click", guardQuickButtons, true);
  window.addEventListener("love-ws", (event) => {
    if (event.detail?.type !== "quick_interaction_danmaku") return;
    const payload = event.detail.payload || {};
    const session = storedSession();
    if (session) markSeen(session, payload.id);
    launchDanmaku(payload.ai_text, payload.id, payload.kind);
  });
  window.setTimeout(replayLatestUnseen, 1400);
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", observeDanmaku, { once: true });
} else {
  observeDanmaku();
}
