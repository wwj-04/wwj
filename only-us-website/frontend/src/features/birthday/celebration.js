const BIRTHDAY_EVENT = "love-birthday-celebration";
const FETCH_WRAPPED = Symbol.for("love.birthday.fetch-wrapped");

let activeCelebration = null;
let reopenButton = null;
let reopenPositionCleanup = null;

const localPreviewEnabled = () => {
  const localHost = window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
  return localHost && new URLSearchParams(window.location.search).get("birthday_preview") === "1";
};

const localPreviewPayload = () => ({
  kind: "birthday",
  name: "亲爱的",
  title: "亲爱的，生日快乐",
  eyebrow: "今天 · 只属于你的日子",
  message: "愿新一岁的每一天，都有好心情、好运气，也一直有人认真地爱着你。",
  signature: "来自最爱你的那个人",
  date: new Date().toISOString().slice(0, 10),
  preview: true,
});

const setPrivateInteractionPreview = (enabled) => {
  if (enabled) {
    document.documentElement.dataset.birthdayInteractionPreview = "1";
    return;
  }
  delete document.documentElement.dataset.birthdayInteractionPreview;
};

const element = (tag, className = "", text = "") => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
};

const hideReopenButton = () => {
  reopenPositionCleanup?.();
  reopenPositionCleanup = null;
  reopenButton?.remove();
  reopenButton = null;
};

const keepReopenButtonAboveReminder = (button) => {
  const position = () => {
    const reminder = document.querySelector(".reminder-widget");
    if (!(reminder instanceof HTMLElement)) {
      button.style.removeProperty("top");
      button.style.removeProperty("bottom");
      button.style.removeProperty("right");
      return;
    }
    const rect = reminder.getBoundingClientRect();
    const gap = window.innerWidth <= 900 ? 9 : 10;
    button.style.top = `${Math.max(10, rect.top - button.offsetHeight - gap)}px`;
    button.style.right = `${Math.max(10, window.innerWidth - rect.right)}px`;
    button.style.bottom = "auto";
  };

  position();
  const reminder = document.querySelector(".reminder-widget");
  const observer = typeof ResizeObserver === "function" ? new ResizeObserver(position) : null;
  if (reminder) observer?.observe(reminder);
  window.addEventListener("resize", position);
  reopenPositionCleanup = () => {
    observer?.disconnect();
    window.removeEventListener("resize", position);
  };
};

const showReopenButton = (payload) => {
  hideReopenButton();
  const button = element("button", "birthday-reopen");
  button.type = "button";
  button.setAttribute("aria-label", "重新打开生日祝福");
  button.append(element("span", "birthday-reopen-icon", "♡"), element("span", "", "生日祝福"));
  button.addEventListener("click", () => {
    hideReopenButton();
    showCelebration(payload);
  });
  document.body.appendChild(button);
  reopenButton = button;
  keepReopenButtonAboveReminder(button);
  window.requestAnimationFrame(() => button.classList.add("is-visible"));
};

const closeCelebration = () => {
  if (!activeCelebration) return;
  const { root, previousFocus, payload } = activeCelebration;
  activeCelebration = null;
  root.classList.add("is-closing");
  document.body.classList.remove("birthday-celebration-open");
  window.setTimeout(() => {
    root.remove();
    showReopenButton(payload);
  }, 260);
  if (previousFocus instanceof HTMLElement) previousFocus.focus({ preventScroll: true });
};

const makeConfetti = (root) => {
  const colors = ["#d75b68", "#f1b55d", "#f8d9d0", "#8f9e7e", "#fff4d9"];
  for (let index = 0; index < 28; index += 1) {
    const piece = element("i", "birthday-confetti-piece");
    piece.style.setProperty("--x", `${(index * 37) % 101}%`);
    piece.style.setProperty("--delay", `${(index % 9) * -0.42}s`);
    piece.style.setProperty("--duration", `${4.6 + (index % 5) * 0.55}s`);
    piece.style.setProperty("--drift", `${((index % 7) - 3) * 13}px`);
    piece.style.setProperty("--turn", `${180 + (index % 6) * 65}deg`);
    piece.style.setProperty("--paper", colors[index % colors.length]);
    root.appendChild(piece);
  }
};

const makeCake = () => {
  const scene = element("div", "birthday-cake-scene");
  scene.setAttribute("aria-hidden", "true");

  const halo = element("div", "birthday-cake-halo");
  const cake = element("div", "birthday-cake");
  const candle = element("div", "birthday-candle");
  candle.append(element("i", "birthday-flame"), element("span", "birthday-wick"));

  const top = element("div", "birthday-cake-tier birthday-cake-top");
  top.append(element("span", "birthday-icing"));
  const bottom = element("div", "birthday-cake-tier birthday-cake-bottom");
  bottom.append(element("span", "birthday-icing"));
  const plate = element("div", "birthday-cake-plate");

  cake.append(candle, top, bottom, plate);
  scene.append(halo, cake);
  return scene;
};

const showCelebration = (payload = {}) => {
  if (!payload || payload.kind !== "birthday") return;
  if (activeCelebration) closeCelebration();
  hideReopenButton();

  const previousFocus = document.activeElement;
  const root = element("div", "birthday-celebration");
  root.setAttribute("role", "dialog");
  root.setAttribute("aria-modal", "true");
  root.setAttribute("aria-labelledby", "birthday-celebration-title");

  const wash = element("div", "birthday-celebration-wash");
  const confetti = element("div", "birthday-confetti");
  makeConfetti(confetti);

  const card = element("section", "birthday-letter");
  const close = element("button", "birthday-close", "×");
  close.type = "button";
  close.setAttribute("aria-label", "关闭生日祝福");

  const eyebrow = element("p", "birthday-eyebrow", payload.eyebrow || "今天 · 只属于你的日子");
  const title = element("h2", "", payload.title || `${payload.name || "你"}，生日快乐`);
  title.id = "birthday-celebration-title";
  const message = element("div", "birthday-message");
  const paragraphs = String(payload.message || "愿新一岁的每一天，都被温柔和爱意包围。")
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean);
  paragraphs.forEach((paragraph) => message.append(element("p", "", paragraph)));

  const flourish = element("div", "birthday-flourish");
  flourish.setAttribute("aria-hidden", "true");
  flourish.append(element("span"), element("i", "", "♥"), element("span"));

  const signature = element("p", "birthday-signature", payload.signature || "来自最爱你的那个人");
  const accept = element("button", "birthday-accept", "收下这份祝福");
  accept.type = "button";

  card.append(close, eyebrow, makeCake(), title, message, flourish, signature, accept);
  root.append(wash, confetti, card);
  document.body.appendChild(root);
  document.body.classList.add("birthday-celebration-open");
  activeCelebration = { root, previousFocus, payload };

  close.addEventListener("click", closeCelebration);
  accept.addEventListener("click", closeCelebration);
  root.addEventListener("click", (event) => {
    if (event.target === root || event.target === wash) closeCelebration();
  });
  window.requestAnimationFrame(() => {
    root.classList.add("is-visible");
    close.focus({ preventScroll: true });
  });
};

const requestDetails = (resource, options) => {
  const url = typeof resource === "string" || resource instanceof URL ? String(resource) : resource?.url || "";
  const method = String(options?.method || resource?.method || "GET").toUpperCase();
  try {
    return { method, pathname: new URL(url, window.location.origin).pathname };
  } catch {
    return { method, pathname: "" };
  }
};

const storedLoginContext = () => {
  try {
    const auth = JSON.parse(window.localStorage.getItem("loveUser") || "null");
    const space = JSON.parse(window.localStorage.getItem("loveSpace") || "null");
    if (!auth?.token || !space?.id) return null;
    return { token: String(auth.token), spaceId: String(space.id) };
  } catch {
    return null;
  }
};

const installCheckinResponseListener = () => {
  if (window.fetch[FETCH_WRAPPED]) return;
  const originalFetch = window.fetch.bind(window);
  const wrappedFetch = async (...args) => {
    const response = await originalFetch(...args);
    const details = requestDetails(args[0], args[1]);
    if (response.ok && details.pathname === "/api/checkins") {
      response.clone().json().then((data) => {
        const checkedToday = Array.isArray(data?.items)
          && data.items.some((item) => item?.date === data?.today);
        const localPreview = localPreviewEnabled() && (details.method === "POST" || checkedToday)
          ? localPreviewPayload()
          : null;
        const celebration = data?.birthday_celebration || localPreview;
        setPrivateInteractionPreview(Boolean(celebration?.preview));
        if (details.method === "POST") {
          if (celebration) window.dispatchEvent(new CustomEvent(BIRTHDAY_EVENT, { detail: celebration }));
          return;
        }
        if (details.method === "GET") {
          if (celebration && !activeCelebration && !reopenButton) showReopenButton(celebration);
          if (!celebration && !activeCelebration) hideReopenButton();
        }
      }).catch(() => {});
    }
    return response;
  };
  wrappedFetch[FETCH_WRAPPED] = true;
  window.fetch = wrappedFetch;
};

window.addEventListener(BIRTHDAY_EVENT, (event) => showCelebration(event.detail));
window.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && activeCelebration) closeCelebration();
});

installCheckinResponseListener();
const loginContext = storedLoginContext();
if (loginContext) {
  void window.fetch("/api/checkins", {
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${loginContext.token}`,
      "X-Space-Id": loginContext.spaceId,
    },
  }).catch(() => {});
}

export { showCelebration };
