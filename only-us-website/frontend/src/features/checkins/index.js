const CHECKIN_LOVE_SCENES = [
  "今天的喜欢准时打了卡，",
  "你们又把平凡的一天收进了共同回忆，",
  "两颗心隔着距离认真回应，",
  "今天的偏爱依旧没有迟到，",
  "相隔再远也没有忘记彼此，",
  "你们给今天留下了一枚小小印章，",
  "喜欢正在一天一天变得具体，",
  "今天也有人稳稳站在你这一边，",
  "想念被好好放进了今天，",
  "两个人又一起完成了一件小事，",
  "今天的心意已经被彼此签收，",
  "你们认真走过的日子又多了一页，",
  "这一声回应让今天有了特别的意义，",
  "见不到面的日子也在好好相爱，",
  "今天也没有忘记向彼此靠近，",
  "属于你们的默契又悄悄增加了一点，",
  "平凡的一天因为共同出现而闪了一下，",
];

const CHECKIN_COOLDOWN_MS = 10 * 1000;

const checkinState = {
  busy: false,
  cooldownUntil: 0,
};

const delay = (milliseconds) => new Promise((resolve) => window.setTimeout(resolve, milliseconds));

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

const fetchMutualCheckin = async (current) => {
  const response = await fetch("/api/checkins/mutual", {
    headers: {
      Authorization: `Bearer ${current.auth.token}`,
      "X-Space-Id": String(current.space.id),
    },
  });
  if (!response.ok) throw new Error("checkin unavailable");
  return response.json();
};

const stableHash = (value) => {
  let hash = 0;
  for (const character of String(value)) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  return hash;
};

const combinedLoveLine = (today, spaceId, days) => {
  const dayNumber = Math.floor(Date.parse(`${today || "1970-01-01"}T00:00:00Z`) / 86400000) || 0;
  const spaceSeed = stableHash(spaceId);
  const sceneIndex = (spaceSeed + dayNumber + days * 3) % CHECKIN_LOVE_SCENES.length;
  return `共同签到第${days}天，${CHECKIN_LOVE_SCENES[sceneIndex]}`;
};

const checkinDanmakuText = (data, spaceId) => {
  const users = Array.isArray(data?.users) ? data.users : [];
  const checked = users.filter((user) => user.checked);
  const waiting = users.filter((user) => !user.checked);

  if (checked.length === 1 && waiting.length) {
    const firstName = checked[0].name || "TA";
    const waitingName = waiting[0].name || "另一半";
    return `${firstName}先签到啦，快去催${waitingName}来看看吧`;
  }

  if (data?.all_checked) {
    const days = Math.max(1, Number(data.mutual_streak) || 1);
    return combinedLoveLine(data.today, spaceId, days);
  }

  return "今天还没人签到，看看谁先来吧。";
};

const launchCheckinDanmaku = (text, kind = "checkin") => {
  window.dispatchEvent(new CustomEvent("love-danmaku-request", {
    detail: { text, kind },
  }));
};

const loadStateAfterClick = async (current, waitForFirstCheckin) => {
  if (waitForFirstCheckin) await delay(450);
  const attempts = waitForFirstCheckin ? 6 : 1;
  let data = null;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    data = await fetchMutualCheckin(current);
    if (!waitForFirstCheckin || data.users?.some((user) => user.checked)) break;
    await delay(450);
  }
  return data;
};

const showCheckinDanmaku = async (card, waitForFirstCheckin = false, bypassCooldown = false) => {
  const now = Date.now();
  if (checkinState.busy) return;
  if (!bypassCooldown && now < checkinState.cooldownUntil) return;
  const current = session();
  if (!current) return;

  checkinState.busy = true;
  checkinState.cooldownUntil = now + CHECKIN_COOLDOWN_MS;
  card.classList.remove("checkin-tapped");
  void card.offsetWidth;
  card.classList.add("checkin-tapped");
  window.setTimeout(() => card.classList.remove("checkin-tapped"), 360);

  try {
    const data = await loadStateAfterClick(current, waitForFirstCheckin);
    const text = checkinDanmakuText(data, current.space.id);
    launchCheckinDanmaku(text);
  } catch {
    checkinState.cooldownUntil = 0;
    // The existing check-in action remains usable even if this optional text fails.
  } finally {
    checkinState.busy = false;
  }
};

const decorateCheckinCards = (root = document) => {
  root.querySelectorAll?.(".checkin-dual").forEach((card) => {
    card.dataset.checkinDanmaku = "1";
    if (!card.hasAttribute("tabindex")) card.tabIndex = 0;
    if (!card.hasAttribute("aria-label")) card.setAttribute("aria-label", "查看今天的共同签到");
  });
};

const startCheckinDanmaku = () => {
  decorateCheckinCards();
  new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes) {
        if (!(node instanceof HTMLElement)) continue;
        if (node.matches(".checkin-dual")) decorateCheckinCards(node.parentElement || document);
        else decorateCheckinCards(node);
      }
    }
  }).observe(document.body, { childList: true, subtree: true });

  document.addEventListener("click", (event) => {
    const card = event.target.closest?.(".checkin-dual");
    if (!card) return;
    const checkinButton = event.target.closest?.(".checkin-pill");
    const otherButton = event.target.closest?.("button");
    if (otherButton && !checkinButton) return;
    showCheckinDanmaku(card, Boolean(checkinButton), Boolean(checkinButton));
  });

  document.addEventListener("keydown", (event) => {
    if (event.target.matches?.(".checkin-dual") && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      showCheckinDanmaku(event.target);
    }
  });
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", startCheckinDanmaku, { once: true });
} else {
  startCheckinDanmaku();
}
