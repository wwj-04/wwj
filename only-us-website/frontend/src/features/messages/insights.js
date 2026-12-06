const HOME_MESSAGE_LIMIT = 10;
const MESSAGE_INSIGHT_LIMIT = 7;
const MESSAGE_INSIGHT_WINDOW_MS = 60 * 1000;

const insightState = {
  messages: [],
  recentClicks: [],
  busyId: "",
};

const session = () => {
  try {
    const auth = JSON.parse(localStorage.getItem("loveUser") || "null");
    const space = JSON.parse(localStorage.getItem("loveSpace") || "null");
    if (!auth?.token || !space?.id) return null;
    return { auth, space };
  } catch {
    return null;
  }
};

const launchDanmaku = (text, kind = "message") => {
  const value = String(text || "").trim();
  if (!value) return;
  const node = document.createElement("div");
  node.className = `quick-danmaku quick-danmaku-${kind}`;
  node.dataset.danmakuClone = "1";
  node.dataset.interactionId = `message-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  node.textContent = value;
  document.body.appendChild(node);
};

const rememberMessages = (items) => {
  if (!Array.isArray(items)) return;
  insightState.messages = items.slice(-HOME_MESSAGE_LIMIT);
  window.setTimeout(syncHomeRows, 80);
};

const refreshMessages = async () => {
  const current = session();
  if (!current) return;
  try {
    const response = await fetch("/api/messages", {
      headers: {
        Authorization: `Bearer ${current.auth.token}`,
        "X-Space-Id": String(current.space.id),
      },
    });
    if (response.ok) rememberMessages(await response.json());
  } catch {
    // Message insights are optional; keep the page quiet if this fails.
  }
};

const installFetchHook = () => {
  if (window.__loveMessageInsightFetchHook) return;
  window.__loveMessageInsightFetchHook = true;
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const response = await originalFetch(...args);
    try {
      const url = typeof args[0] === "string" ? args[0] : args[0]?.url || "";
      const method = String(args[1]?.method || "GET").toUpperCase();
      if (response.ok && method === "GET" && new URL(url, window.location.origin).pathname === "/api/messages") {
        response.clone().json().then(rememberMessages).catch(() => {});
      }
    } catch {
      // The hook should never affect normal page requests.
    }
    return response;
  };
};

const itemFromId = (id) => insightState.messages.find((item) => Number(item.id) === Number(id)) || null;

const syncHomeRows = () => {
  const rows = [...document.querySelectorAll(".home-board .home-board-list > .chat-row")];
  if (!rows.length) return;
  const visible = insightState.messages.slice(-rows.length);
  rows.forEach((row, index) => {
    const item = visible[index];
    if (!item?.id) return;
    row.dataset.messageId = String(item.id);
    row.classList.add("chat-row-insight-ready");
    const bubble = row.querySelector(".chat-bubble");
    if (bubble) {
      bubble.setAttribute("role", "button");
      bubble.setAttribute("tabindex", "0");
      bubble.setAttribute("title", "点一下，让小屋读懂这句悄悄话");
    }
  });
};

const messageFromRow = (row) => {
  const id = Number(row?.dataset.messageId || 0);
  return itemFromId(id);
};

const canRequestInsight = () => {
  const now = Date.now();
  insightState.recentClicks = insightState.recentClicks.filter((time) => now - time < MESSAGE_INSIGHT_WINDOW_MS);
  if (insightState.recentClicks.length >= MESSAGE_INSIGHT_LIMIT) return false;
  insightState.recentClicks.push(now);
  return true;
};

const requestInsight = async (item) => {
  const current = session();
  if (!current || !item?.id || insightState.busyId === String(item.id)) return;
  if (!canRequestInsight()) {
    launchDanmaku("等会儿再试试吧~", "notice");
    return;
  }
  insightState.busyId = String(item.id);
  try {
    const response = await fetch(`/api/messages/${item.id}/insight`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${current.auth.token}`,
        "X-Space-Id": String(current.space.id),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "这句悄悄话先藏起来，下次再读~");
    launchDanmaku(data.text, "message");
  } catch (error) {
    launchDanmaku(error.message || "这句悄悄话先藏起来，下次再读~", "notice");
  } finally {
    insightState.busyId = "";
  }
};

const handleMessageClick = (event) => {
  const bubble = event.target.closest?.(".home-board .chat-bubble");
  if (!bubble) return;
  const row = bubble.closest(".chat-row");
  const item = messageFromRow(row);
  if (!item) return;
  requestInsight(item);
};

const handleMessageKeydown = (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const bubble = event.target.closest?.(".home-board .chat-bubble");
  if (!bubble) return;
  event.preventDefault();
  handleMessageClick(event);
};

const observeHomeBoard = () => {
  syncHomeRows();
  window.setTimeout(refreshMessages, 300);
  const observer = new MutationObserver(syncHomeRows);
  observer.observe(document.body, { childList: true, subtree: true });
  document.addEventListener("click", handleMessageClick);
  document.addEventListener("keydown", handleMessageKeydown);
  window.addEventListener("love-ws", (event) => {
    const detail = event.detail || {};
    if (detail.type === "message" && detail.payload) {
      rememberMessages([...insightState.messages, detail.payload].slice(-HOME_MESSAGE_LIMIT));
    }
    if (detail.type === "message_delete" && detail.payload?.id) {
      rememberMessages(insightState.messages.filter((item) => item.id !== detail.payload.id));
    }
  });
  window.addEventListener("love-app-refresh", refreshMessages);
};

installFetchHook();

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", observeHomeBoard, { once: true });
} else {
  observeHomeBoard();
}
