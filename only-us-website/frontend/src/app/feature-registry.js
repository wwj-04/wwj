const featureLoaders = [
  ["互动按钮", () => import("../features/interactions/buttons.js")],
  ["提醒TA", () => import("../features/reminders/widget.jsx")],
  ["背景制作", () => import("../features/backgrounds/studio.js")],
  ["互动弹幕", () => import("../features/interactions/danmaku.js")],
  ["距离弹幕", () => import("../features/interactions/distance.js")],
  ["生日惊喜", () => import("../features/birthday/celebration.js")],
  ["签到互动", () => import("../features/checkins/index.js")],
  ["时间互动", () => import("../features/time/index.js")],
  ["悄悄话回应", () => import("../features/messages/insights.js")],
  ["通知诊断", () => import("../features/notifications/diagnostics.js")],
  ["页面刷新", () => import("../features/refresh/index.js")],
  ["资料与邀请", () => import("../features/profile/editor.js")],
  ["天气定位", () => import("../features/weather/location.js")],
];

let featureLoadPromise = null;

const hasAuthenticatedShell = () => Boolean(document.querySelector(".couple-avatar-card"));

async function loadFeatureModules() {
  for (const [name, loadFeature] of featureLoaders) {
    try {
      await loadFeature();
    } catch (error) {
      console.error(`功能模块加载失败：${name}`, error);
    }
  }
}

export function loadAuthenticatedFeatures() {
  featureLoadPromise ||= loadFeatureModules();
  return featureLoadPromise;
}

export function loadFeaturesAfterLogin() {
  if (hasAuthenticatedShell()) {
    void loadAuthenticatedFeatures();
    return;
  }

  const root = document.getElementById("root") || document.body;
  const observer = new MutationObserver(() => {
    if (!hasAuthenticatedShell()) return;
    observer.disconnect();
    void loadAuthenticatedFeatures();
  });

  observer.observe(root, { childList: true, subtree: true });
}
