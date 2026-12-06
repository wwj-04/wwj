const quickKinds = [
  { kind: "miss_you", label: "想你了", skin: "heart" },
  { kind: "what_doing", label: "在干嘛", skin: "question" },
  { kind: "drink_water", label: "多喝水", skin: "water" },
  { kind: "unhappy", label: "he~tui", skin: "unhappy" },
];

const counts = Object.fromEntries(quickKinds.map((item) => [item.kind, 0]));
const skinToKind = Object.fromEntries(quickKinds.map((item) => [item.skin, item.kind]));
const labelToKind = Object.fromEntries(quickKinds.map((item) => [item.label, item.kind]));
let refreshTimer = 0;
let latestTimer = 0;
let latestItemId = "";
let toastTimer = 0;

const signalText = {
  miss_you: "发出想你信号",
  what_doing: "发出在干嘛信号",
  drink_water: "发出多喝水提醒",
  unhappy: "吐了口水",
};

const toastFaces = {
  miss_you: "♡",
  what_doing: "?",
  drink_water: "水",
  unhappy: "tui",
};

const toastPhrases = {
  miss_you: [
    "突然好想{to}，想把这一秒悄悄送过去",
    "{from}发出一颗想念小信号，目的地是{to}",
    "今天的风刚好，适合告诉{to}：我想你了",
    "{from}把想念揉成一颗小心心，送给{to}",
    "这一秒有点想{to}，比上一秒还多一点",
    "{from}偷偷按下想你按钮，让{to}快点收到",
    "想念正在路上，轻轻飞向{to}",
    "{from}的心动小信号，已经发给{to}啦",
    "不忙的时候也想{to}，忙的时候更想",
    "{to}，有人刚刚很认真地想你了一下",
  ],
  what_doing: [
    "{from}想知道{to}现在在干嘛",
    "小问号出发啦，去看看{to}在忙什么",
    "{from}有点好奇，{to}是不是也在偷偷想人",
    "叮咚，{from}向{to}发送了一个在干嘛",
    "{to}在干嘛呀，{from}的好奇心冒出来了",
    "一个轻轻的小问号，飞到了{to}身边",
    "{from}想戳戳{to}：现在在做什么呢",
    "这条消息没有别的意思，就是想找{to}说说话",
    "{from}的小问号排队出发，第一站是{to}",
    "{to}，有人想知道你此刻的小日常",
  ],
  drink_water: [
    "{from}提醒{to}喝口水，别忙到忘记自己",
    "多喝水提醒送达，{to}要照顾好自己",
    "{from}给{to}递来一杯温柔的水",
    "{to}，该喝一口水啦，这是{from}的提醒",
    "再忙也要喝水，{from}已经替{to}记着了",
    "一杯水小提醒，从{from}送到{to}身边",
    "{from}说：{to}先喝水，再继续忙",
    "补水时间到，{to}要乖乖喝一口",
    "{from}把关心装进水杯里，递给{to}",
    "{to}今天也要好好喝水，好好被爱",
  ],
  unhappy: [
    "he~tui吐了个口水给{to}",
  ],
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

const buttonKind = (button) => {
  if (!button) return "";
  const skin = [...button.closest(".quick-action-skin")?.classList || []]
    .find((name) => name.startsWith("skin-"))
    ?.replace("skin-", "");
  if (skinToKind[skin]) return skinToKind[skin];
  const text = (button.textContent || "").trim();
  return quickKinds.find((item) => text.startsWith(item.label))?.kind || "";
};

const renderButton = (button) => {
  const kind = buttonKind(button);
  const meta = quickKinds.find((item) => item.kind === kind);
  if (!meta) return;
  const nextCount = String(counts[kind] || 0);
  let label = button.querySelector(".quick-label-text");
  let chip = button.querySelector(".quick-count-chip");
  if (
    button.dataset.quickKind === kind &&
    button.dataset.count === nextCount &&
    label?.textContent === meta.label &&
    chip?.textContent === nextCount
  ) {
    return;
  }
  button.dataset.quickKind = kind;
  button.dataset.count = nextCount;
  if (!label) {
    label = document.createElement("span");
    label.className = "quick-label-text";
  }
  if (!chip) {
    chip = document.createElement("small");
    chip.className = "quick-count-chip";
  }
  label.textContent = meta.label;
  chip.textContent = nextCount;
  button.replaceChildren(label, chip);
};

const renderAll = () => {
  document.querySelectorAll(".quick-action-button").forEach(renderButton);
  document.querySelectorAll(".quick-interaction-zone .miss-you-bubble").forEach((node) => {
    node.hidden = true;
  });
};

const setCounts = (next) => {
  quickKinds.forEach(({ kind }) => {
    const value = Number(next?.[kind]);
    counts[kind] = Number.isFinite(value) && value >= 0 ? value : counts[kind] || 0;
  });
  renderAll();
};

const fetchCounts = async () => {
  const current = session();
  if (!current) return;
  try {
    const response = await fetch("/api/interactions/counts", {
      headers: {
        Authorization: `Bearer ${current.auth.token}`,
        "X-Space-Id": String(current.space.id),
      },
    });
    if (!response.ok) return;
    setCounts(await response.json());
  } catch {
    // Counts are decorative; the page should keep working if this refresh fails.
  }
};

const relativeTime = (value) => {
  const time = new Date(value || "").getTime();
  if (!Number.isFinite(time)) return "刚刚";
  const diff = Math.max(0, Date.now() - time);
  const minute = 60 * 1000;
  const hour = 60 * minute;
  const day = 24 * hour;
  if (diff < minute) return "刚刚";
  if (diff < hour) return `${Math.floor(diff / minute)}分钟前`;
  if (diff < day) return `${Math.floor(diff / hour)}个小时前`;
  return `${Math.floor(diff / day)}天前`;
};

const formatTemplate = (template, item = {}) => {
  const from = String(item.from_name || item.from || "TA").trim() || "TA";
  const to = String(item.to_name || item.to || "TA").trim() || "TA";
  return template.replaceAll("{from}", from).replaceAll("{to}", to);
};

const pickToastText = (kind, item) => {
  const pool = toastPhrases[kind] || toastPhrases.miss_you;
  const id = Number(item?.id);
  const index = Number.isFinite(id) && id > 0 ? (id - 1) % pool.length : 0;
  const template = pool[index] || pool[0];
  return formatTemplate(template, item);
};

const latestMessage = (item) => {
  const kind = item?.kind;
  const ago = relativeTime(item?.timestamp);
  const from = String(item?.from_name || item?.from || "TA").trim() || "TA";
  const to = String(item?.to_name || item?.to || "TA").trim() || "TA";
  if (kind === "unhappy") return { name: from, text: `${ago}he~tui吐了个口水给${to}` };
  return { name: from, text: `${ago}${signalText[kind] || "发出小信号"}` };
};

const renderLatestSignal = (item) => {
  const zone = document.querySelector(".quick-interaction-zone");
  if (!zone) return;
  const kind = item?.kind;
  if (!signalText[kind]) return;
  const id = String(item.id || `${kind}-${item.timestamp || Date.now()}`);
  if (latestItemId === id && zone.querySelector(".quick-latest-signal")) return;
  latestItemId = id;
  document.querySelectorAll(".quick-interaction-zone .miss-you-bubble").forEach((node) => {
    node.hidden = true;
  });
  let node = zone.querySelector(".quick-latest-signal");
  if (!node) {
    node = document.createElement("div");
    node.className = "quick-latest-signal";
    zone.prepend(node);
  }
  node.dataset.kind = kind;
  const message = latestMessage(item);
  node.innerHTML = `
    <span class="quick-latest-icon" aria-hidden="true"></span>
    <b></b>
    <span></span>
  `;
  node.querySelector("b").textContent = message.name;
  node.querySelector("span:last-child").textContent = message.text;
};

const showSendToast = (kind, item) => {
  if (!toastFaces[kind]) return;
  window.clearTimeout(toastTimer);
  document.querySelectorAll(".quick-send-toast").forEach((node) => node.remove());
  const node = document.createElement("div");
  node.className = "quick-send-toast";
  node.dataset.kind = kind;
  node.setAttribute("role", "status");
  const face = document.createElement("span");
  face.className = "quick-send-face";
  face.textContent = toastFaces[kind];
  const text = document.createElement("b");
  text.textContent = pickToastText(kind, item);
  node.append(face, text);
  document.body.appendChild(node);
  toastTimer = window.setTimeout(() => {
    node.classList.add("is-leaving");
    window.setTimeout(() => node.remove(), 260);
  }, 3800);
};

const fetchLatestSignal = async () => {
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
    const latest = items.find((item) => signalText[item?.kind]);
    if (latest) renderLatestSignal(latest);
  } catch {
    // This is only a small status strip; leave the page alone if it fails.
  }
};

const scheduleFetchCounts = (delay = 120) => {
  window.clearTimeout(refreshTimer);
  refreshTimer = window.setTimeout(fetchCounts, delay);
};

const scheduleFetchLatestSignal = (delay = 160) => {
  window.clearTimeout(latestTimer);
  latestTimer = window.setTimeout(fetchLatestSignal, delay);
};

const pulseButton = (button) => {
  if (!button || button.disabled) return;
  const skin = button.closest(".quick-action-skin");
  skin?.classList.remove("quick-tapped");
  button.classList.remove("quick-tapped");
  void button.offsetWidth;
  skin?.classList.add("quick-tapped");
  button.classList.add("quick-tapped");
  window.setTimeout(() => {
    skin?.classList.remove("quick-tapped");
    button.classList.remove("quick-tapped");
  }, 760);
};

const installFetchHook = () => {
  if (window.__loveQuickCountsFetchHook) return;
  window.__loveQuickCountsFetchHook = true;
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const response = await originalFetch(...args);
    try {
      const url = typeof args[0] === "string" ? args[0] : args[0]?.url || "";
      const method = String(args[1]?.method || "GET").toUpperCase();
      if (response.ok && method === "POST" && url.includes("/api/interactions")) {
        response.clone().json().then((item) => {
          if (item?.kind && Object.hasOwn(counts, item.kind)) {
            counts[item.kind] = (counts[item.kind] || 0) + 1;
            renderAll();
            renderLatestSignal(item);
            showSendToast(item.kind, item);
          } else {
            scheduleFetchCounts(800);
            scheduleFetchLatestSignal(900);
          }
        }).catch(() => {
          scheduleFetchCounts(800);
          scheduleFetchLatestSignal(900);
        });
      }
    } catch {
      scheduleFetchCounts(800);
      scheduleFetchLatestSignal(900);
    }
    return response;
  };
};

const observeButtons = () => {
  renderAll();
  scheduleFetchCounts(300);
  scheduleFetchLatestSignal(420);
  const observer = new MutationObserver(renderAll);
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
  document.addEventListener("pointerdown", (event) => {
    const button = event.target.closest?.(".quick-action-button");
    if (button) pulseButton(button);
  }, true);
  window.addEventListener("love-ws", (event) => {
    if (event.detail?.type !== "quick_interaction") return;
    const kind = event.detail.payload?.kind;
    if (kind && Object.hasOwn(counts, kind)) {
      counts[kind] = (counts[kind] || 0) + 1;
      renderAll();
      renderLatestSignal({
        id: event.detail.payload?.id,
        kind,
        from: event.detail.payload?.from,
        timestamp: event.detail.payload?.timestamp,
        to: event.detail.payload?.to,
      });
    } else {
      scheduleFetchCounts(500);
      scheduleFetchLatestSignal(650);
    }
  });
  window.addEventListener("focus", () => {
    scheduleFetchCounts(300);
    scheduleFetchLatestSignal(420);
  });
  window.addEventListener("love-app-refresh", () => {
    scheduleFetchCounts(120);
    scheduleFetchLatestSignal(220);
  });
};

installFetchHook();

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", observeButtons, { once: true });
} else {
  observeButtons();
}
