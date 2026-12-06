const QUICK_COOLDOWN_MS = 15 * 1000;
const REPLAY_WINDOW_MS = 12 * 60 * 60 * 1000;
const BIRTHDAY_DANMAKU_TEXT = "生日快乐，亲爱的";
const BIRTHDAY_PREVIEW_TRIGGER_SELECTOR = [
  ".quick-action-button",
  ".miss-you-btn",
  ".weather-card-new",
  ".weather-distance",
  ".checkin-dual",
  ".known-metric",
  ".next-meeting-card",
  ".home-board .chat-bubble",
].join(", ");

const danmakuState = {
  queue: [],
  serial: 0,
  seenKeys: new Set(),
  recentText: new Map(),
  laneBusyUntil: Array(8).fill(0),
  laneCursor: 0,
  quickCooldownUntil: 0,
  cooldownNoticeUntil: 0,
  weatherClickedAt: 0,
};

const session = () => {
  try {
    const auth = JSON.parse(localStorage.getItem("loveUser") || "null");
    const space = JSON.parse(localStorage.getItem("loveSpace") || "null");
    if (!auth?.token || !auth?.user?.identity || !space?.id) return null;
    return { auth, space };
  } catch {
    return null;
  }
};

const isLocalBirthdayPreview = () => {
  const localHost = window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
  return localHost && new URLSearchParams(window.location.search).get("birthday_preview") === "1";
};

const isPrivateBirthdayPreview = () => (
  document.documentElement.dataset.birthdayInteractionPreview === "1"
);

const isBirthdayDanmakuMode = () => isPrivateBirthdayPreview() || isLocalBirthdayPreview();

const seenStorageKey = (current) => (
  `loveSeenDanmaku:${current.space.id}:${current.auth.user.id || current.auth.user.identity}`
);

const markSeen = (current, interactionId) => {
  const id = Number(interactionId) || 0;
  if (!id) return;
  const key = seenStorageKey(current);
  const previous = Number(localStorage.getItem(key) || 0);
  if (id > previous) localStorage.setItem(key, String(id));
};

const kindFromNode = (node) => {
  const className = [...node.classList].find((name) => name.startsWith("quick-danmaku-"));
  return className?.replace("quick-danmaku-", "") || "message";
};

const durationForWidth = (textWidth) => {
  const mobile = window.innerWidth <= 560;
  const viewportWidth = Math.max(window.innerWidth, 320);
  const travelDistance = viewportWidth + Math.max(Number(textWidth) || 0, 64) + 48;
  const pixelsPerSecond = mobile ? 96 : 126;
  const minimum = mobile ? 7.2 : 8;
  const maximum = mobile ? 13 : 14;
  return Math.min(maximum, Math.max(minimum, travelDistance / pixelsPerSecond));
};

const laneCount = () => (window.innerWidth <= 560 ? 6 : 8);

const laneTop = (lane) => {
  const mobile = window.innerWidth <= 560;
  return `${((mobile ? 12 : 11) + lane * (mobile ? 8.4 : 6.5)).toFixed(1)}%`;
};

const claimFreeLane = () => {
  const now = Date.now();
  const count = laneCount();
  for (let offset = 0; offset < count; offset += 1) {
    const lane = (danmakuState.laneCursor + offset) % count;
    if ((danmakuState.laneBusyUntil[lane] || 0) <= now) {
      danmakuState.laneCursor = (lane + 1) % count;
      return lane;
    }
  }
  return -1;
};

const pruneRecentText = () => {
  const now = Date.now();
  for (const [key, time] of danmakuState.recentText) {
    if (now - time > 2200) danmakuState.recentText.delete(key);
  }
};

const playAvailable = () => {
  while (danmakuState.queue.length) {
    const lane = claimFreeLane();
    if (lane < 0) return;

    const item = danmakuState.queue.shift();
    const node = document.createElement("div");
    danmakuState.laneBusyUntil[lane] = Number.POSITIVE_INFINITY;
    node.className = `quick-danmaku quick-danmaku-${item.kind}`;
    node.dataset.unifiedDanmaku = "1";
    node.dataset.danmakuClone = "1";
    node.dataset.interactionId = item.id;
    node.dataset.danmakuLane = String(lane);
    node.setAttribute("role", "status");
    node.textContent = item.text;
    node.style.setProperty("--danmaku-top", laneTop(lane));
    node.style.animationPlayState = "paused";
    node.style.visibility = "hidden";
    document.body.appendChild(node);

    const duration = durationForWidth(node.getBoundingClientRect().width);
    node.style.setProperty("--danmaku-duration", `${duration.toFixed(2)}s`);

    let fallbackTimer = 0;
    let removed = false;
    const cleanup = () => {
      if (removed) return;
      removed = true;
      window.clearTimeout(fallbackTimer);
      node.remove();
      danmakuState.laneBusyUntil[lane] = 0;
      playAvailable();
    };
    const checkFinished = () => {
      if (removed) return;
      const animations = node.getAnimations?.() || [];
      const stillMoving = animations.some((animation) => (
        animation.pending
        || animation.playState === "running"
        || animation.playState === "paused"
      ));
      if (stillMoving) {
        fallbackTimer = window.setTimeout(checkFinished, 1500);
        return;
      }
      cleanup();
    };

    node.addEventListener("animationend", cleanup, { once: true });
    node.addEventListener("animationcancel", cleanup, { once: true });
    fallbackTimer = window.setTimeout(checkFinished, Math.ceil(duration * 1000 + 1800));
    window.requestAnimationFrame(() => {
      if (!node.isConnected) return;
      node.style.visibility = "visible";
      node.style.animationPlayState = "running";
    });
  }
};

const enqueueDanmaku = (text, kind = "message", interactionId = "", options = {}) => {
  const birthdayMode = isBirthdayDanmakuMode();
  const effectiveKind = birthdayMode ? "birthday" : kind;
  const rawValue = String(birthdayMode ? BIRTHDAY_DANMAKU_TEXT : text || "").trim();
  const maxLength = effectiveKind === "weather" ? 42 : (window.innerWidth <= 560 ? 30 : 36);
  const characters = Array.from(rawValue);
  const value = characters.length > maxLength
    ? `${characters.slice(0, maxLength - 1).join("")}…`
    : rawValue;
  if (!value) return;

  pruneRecentText();
  const textKey = `${effectiveKind}:${value}`;
  if (!birthdayMode && !options.allowRepeat && Date.now() - (danmakuState.recentText.get(textKey) || 0) < 1800) return;

  const id = String(interactionId || `local-${Date.now()}-${++danmakuState.serial}`);
  const uniqueKey = `${effectiveKind}:${id}`;
  if (danmakuState.seenKeys.has(uniqueKey)) return;
  danmakuState.seenKeys.add(uniqueKey);
  danmakuState.recentText.set(textKey, Date.now());
  if (danmakuState.seenKeys.size > 300) {
    danmakuState.seenKeys = new Set([...danmakuState.seenKeys].slice(-160));
  }

  danmakuState.queue.push({ text: value, kind: effectiveKind, id });
  playAvailable();
};

const showPrivateBirthdayDanmaku = () => {
  enqueueDanmaku(
    BIRTHDAY_DANMAKU_TEXT,
    "birthday",
    `birthday-preview-${Date.now()}-${++danmakuState.serial}`,
    { allowRepeat: true },
  );
};

const shouldHideWeatherCooldown = (node) => (
  Date.now() - danmakuState.weatherClickedAt < 2500
  && node.classList.contains("quick-danmaku-notice")
  && /先等\s*20\s*秒/.test(node.textContent || "")
);

const isQuickCooldownNotice = (node) => (
  node.classList.contains("quick-danmaku-notice")
  && /先等\s*(?:15|20)\s*秒/.test(node.textContent || "")
);

const showQuickCooldownNoticeOnce = (until) => {
  const now = Date.now();
  if (now < danmakuState.cooldownNoticeUntil) return false;
  const effectiveUntil = Math.max(now + 1000, Number(until) || now + QUICK_COOLDOWN_MS);
  danmakuState.cooldownNoticeUntil = effectiveUntil;
  enqueueDanmaku(
    "先等 15 秒，再送下一条吧",
    "notice",
    `quick-cooldown-${Math.ceil(effectiveUntil / 1000)}`,
  );
  return true;
};

const captureBundledDanmaku = (node) => {
  if (!(node instanceof HTMLElement) || !node.matches(".quick-danmaku")) return;
  if (node.dataset.unifiedDanmaku || node.dataset.danmakuCaptured) return;
  node.dataset.danmakuCaptured = "1";
  node.style.display = "none";
  if (shouldHideWeatherCooldown(node)) return;
  if (isQuickCooldownNotice(node)) {
    showQuickCooldownNoticeOnce(
      danmakuState.quickCooldownUntil > Date.now()
        ? danmakuState.quickCooldownUntil
        : Date.now() + QUICK_COOLDOWN_MS,
    );
    return;
  }
  enqueueDanmaku(
    node.textContent,
    kindFromNode(node),
    node.dataset.interactionId || `captured-${Date.now()}-${++danmakuState.serial}`,
  );
};

const handlePointer = (event) => {
  const previewTarget = event.target.closest?.(BIRTHDAY_PREVIEW_TRIGGER_SELECTOR);
  if (previewTarget && isPrivateBirthdayPreview()) {
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
    showPrivateBirthdayDanmaku();
    return;
  }

  if (event.target.closest?.(".weather-card-new")) {
    danmakuState.weatherClickedAt = Date.now();
  }

  const button = event.target.closest?.(".quick-action-button");
  if (!button) return;
  const now = Date.now();
  if (now < danmakuState.quickCooldownUntil) {
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
    showQuickCooldownNoticeOnce(danmakuState.quickCooldownUntil);
    return;
  }

  danmakuState.quickCooldownUntil = now + QUICK_COOLDOWN_MS;
  danmakuState.cooldownNoticeUntil = 0;
};

const handlePreviewKeydown = (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  if (!isPrivateBirthdayPreview()) return;
  const previewTarget = event.target.closest?.(BIRTHDAY_PREVIEW_TRIGGER_SELECTOR);
  if (!previewTarget) return;
  event.preventDefault();
  event.stopPropagation();
  event.stopImmediatePropagation();
  showPrivateBirthdayDanmaku();
};

const replayLatestUnseen = async () => {
  const current = session();
  if (!current) return;
  try {
    const response = await fetch("/api/interactions", {
      headers: {
        Authorization: `Bearer ${current.auth.token}`,
        "X-Space-Id": String(current.space.id),
      },
    });
    if (!response.ok) return;
    const items = await response.json();
    const lastSeen = Number(localStorage.getItem(seenStorageKey(current)) || 0);
    const newestId = Math.max(0, ...items.map((item) => Number(item.id) || 0));
    const cutoff = Date.now() - REPLAY_WINDOW_MS;
    const latest = items.find((item) => (
      Number(item.id) > lastSeen
      && item.to_identity === current.auth.user.identity
      && new Date(item.timestamp).getTime() >= cutoff
    ));
    if (newestId) markSeen(current, newestId);
    if (latest) enqueueDanmaku(latest.receiver_text || latest.ai_text, latest.kind, latest.id);
  } catch {
    // Replaying a missed line is optional; opening the page must stay quiet on failure.
  }
};

const startUnifiedDanmaku = () => {
  document.querySelectorAll(".quick-danmaku").forEach(captureBundledDanmaku);
  new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes) {
        if (!(node instanceof HTMLElement)) continue;
        captureBundledDanmaku(node);
        node.querySelectorAll?.(".quick-danmaku").forEach(captureBundledDanmaku);
      }
    }
  }).observe(document.body, { childList: true, subtree: true });

  document.addEventListener("click", handlePointer, true);
  document.addEventListener("keydown", handlePreviewKeydown, true);
  window.addEventListener("love-danmaku-request", (event) => {
    const detail = event.detail || {};
    enqueueDanmaku(detail.text, detail.kind, detail.id);
  });
  window.addEventListener("love-ws", (event) => {
    if (event.detail?.type !== "quick_interaction_danmaku") return;
    const payload = event.detail.payload || {};
    const current = session();
    if (current) markSeen(current, payload.id);
    enqueueDanmaku(payload.ai_text, payload.kind, payload.id);
  });
  window.setTimeout(replayLatestUnseen, 1400);
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", startUnifiedDanmaku, { once: true });
} else {
  startUnifiedDanmaku();
}
