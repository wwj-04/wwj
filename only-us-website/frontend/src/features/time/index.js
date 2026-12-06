const TOGETHER_LINES = [
  (days) => `在一起${days}天，今天也很喜欢你。`,
  (days) => `第${days}天，普通日子也成了纪念。`,
  (days) => `一起走过${days}天，下一页也有你。`,
  (days) => `${days}天，是慢慢靠近的每一天。`,
  (days) => `在一起第${days}天，依然把你放第一。`,
  (days) => `相爱${days}天，平凡日子有了名字。`,
  (days) => `我们收藏了${days}天，还要继续写。`,
  (days) => `第${days}天的偏爱，今天也没缺席。`,
  (days) => `一起第${days}天，长久正在发生。`,
  (days) => `${days}天的故事，后面继续有我们。`,
];

const NEXT_MEETING_LINES = [
  (date) => `下次见面在${date}，想念开始倒数啦。`,
  (date) => `${date}见，所有等待都会变成拥抱。`,
  (date) => `把${date}圈起来，见面正在靠近。`,
  (date) => `下一次拥抱在${date}，再等等就到啦。`,
  (date) => `${date}是下一站，想念快变成见面了。`,
  (date) => `日历记住了${date}，等待有了方向。`,
];

const timeDanmakuState = new Map();
const TIME_PANEL_COOLDOWN_MS = 10 * 1000;

const todayKey = () => new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
}).format(new Date());

const stableIndex = (value, length) => {
  let hash = 0;
  for (const character of String(value)) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  return hash % length;
};

const launchTimeDanmaku = (text, kind) => {
  const now = Date.now();
  if (now - (timeDanmakuState.get(kind) || 0) < TIME_PANEL_COOLDOWN_MS) return;
  timeDanmakuState.set(kind, now);
  window.dispatchEvent(new CustomEvent("love-danmaku-request", {
    detail: { text, kind },
  }));
};

const togetherText = (panel) => {
  const rawDays = panel.querySelector("b")?.textContent || "0";
  const days = Math.max(0, Number(rawDays.match(/\d+/)?.[0]) || 0);
  const index = stableIndex(`${todayKey()}:together:${days}`, TOGETHER_LINES.length);
  return TOGETHER_LINES[index](days);
};

const nextMeetingText = (card) => {
  const date = (card.querySelector(".next-meeting-date")?.textContent || "还没定").trim();
  if (!date || date.includes("还没定")) {
    return "下次见面还没定，把期待写进日历吧。";
  }
  const detail = (card.querySelector("p")?.textContent || "见面的日子正在靠近").trim().replace(/[。！!，,]+$/, "");
  const index = stableIndex(`${todayKey()}:meeting:${date}:${detail}`, NEXT_MEETING_LINES.length);
  return NEXT_MEETING_LINES[index](date);
};

const tapPanel = (panel) => {
  panel.classList.remove("time-panel-tapped");
  void panel.offsetWidth;
  panel.classList.add("time-panel-tapped");
  window.setTimeout(() => panel.classList.remove("time-panel-tapped"), 340);
};

const showPanelDanmaku = (panel) => {
  if (panel.matches(".known-metric")) {
    tapPanel(panel);
    launchTimeDanmaku(togetherText(panel), "together-time");
    return;
  }
  if (panel.matches(".next-meeting-card")) {
    tapPanel(panel);
    launchTimeDanmaku(nextMeetingText(panel), "next-meeting");
  }
};

const decorateTimePanels = (root = document) => {
  root.querySelectorAll?.(".known-metric, .next-meeting-card").forEach((panel) => {
    if (!panel.hasAttribute("tabindex")) panel.tabIndex = 0;
    if (!panel.hasAttribute("aria-label")) {
      panel.setAttribute("aria-label", panel.matches(".known-metric") ? "查看在一起时间" : "查看下次见面时间");
    }
  });
};

const startTimePanelDanmaku = () => {
  decorateTimePanels();
  new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes) {
        if (!(node instanceof HTMLElement)) continue;
        decorateTimePanels(node.matches(".known-metric, .next-meeting-card") ? node.parentElement || document : node);
      }
    }
  }).observe(document.body, { childList: true, subtree: true });

  document.addEventListener("click", (event) => {
    const panel = event.target.closest?.(".known-metric, .next-meeting-card");
    if (panel) showPanelDanmaku(panel);
  });

  document.addEventListener("keydown", (event) => {
    if (!event.target.matches?.(".known-metric, .next-meeting-card")) return;
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    showPanelDanmaku(event.target);
  });
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", startTimePanelDanmaku, { once: true });
} else {
  startTimePanelDanmaku();
}
