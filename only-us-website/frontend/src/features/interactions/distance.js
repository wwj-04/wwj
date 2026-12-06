const distanceLines = [
  ({ from, to, km }) => `${from}到${to}有${km}公里，但想念不用赶路。`,
  ({ km }) => `这${km}公里被小屋悄悄收好了，下次见面再慢慢还。`,
  ({ from, to }) => `从${from}到${to}，每一段路都藏着一点想见你。`,
  ({ km }) => `距离是${km}公里，靠近是每天一点点。`,
  ({ fromName, toName, km }) => `${fromName}和${toName}隔着${km}公里，也隔不住偏爱。`,
  ({ km }) => `地图说有${km}公里，小屋说已经很近啦。`,
  ({ fromName, toName }) => `${fromName}点了一下距离，想把今天的风吹到${toName}那边。`,
  ({ from, to, km }) => `${from}和${to}之间有${km}公里，心动却不用转车。`,
  ({ km }) => `把${km}公里折成一封信，第一句就是想你。`,
  ({ toName }) => `这一刻，好像离${toName}又近了一点点。`,
  ({ fromName, km }) => `${fromName}看了一眼这${km}公里，然后又想见面了。`,
  ({ from, to }) => `${from}的天气和${to}的晚风，都在帮忙传话。`,
  ({ km }) => `${km}公里不算短，但每天说话就像偷偷缩短了一点。`,
  ({ fromName, toName }) => `${fromName}和${toName}之间，不止有距离，还有好多以后。`,
  ({ km }) => `这条距离线轻轻晃了一下，像是在说快见面吧。`,
  ({ from, to, km }) => `从${from}望向${to}，中间隔着${km}公里的小期待。`,
  ({ toName }) => `想把屏幕这边的一点开心，送到${toName}那里。`,
  ({ km }) => `${km}公里，被今天的小屋标成了“正在靠近”。`,
  ({ fromName, toName }) => `${fromName}刚刚确认了一下：还是很想去见${toName}。`,
  ({ from, to }) => `${from}和${to}不在同一处，但今天也在同一个小屋里。`,
  ({ km }) => `这不是普通的${km}公里，是两个人慢慢奔向见面的路。`,
  ({ fromName }) => `${fromName}点了点距离，心里偷偷亮了一下。`,
  ({ toName, km }) => `离${toName}还有${km}公里，离想念只有一秒。`,
  ({ from, to }) => `${from}到${to}的路很长，但喜欢会自己找到方向。`,
];

const DISTANCE_COOLDOWN_MS = 10 * 1000;

let nextLineIndex = 0;
let lastDistanceTapAt = 0;

const cleanText = (value, fallback) => {
  const text = String(value || "").replace(/\s+/g, " ").trim();
  return text && text !== "--" ? text.slice(0, 16) : fallback;
};

const getDistanceData = () => {
  const cards = [...document.querySelectorAll(".weather-card-new h2")];
  const names = [...document.querySelectorAll(".couple-avatar-name")]
    .map((item) => cleanText(item.textContent, ""))
    .filter(Boolean);
  const from = cleanText(cards[0]?.textContent, "你的城市");
  const to = cleanText(cards[1]?.textContent, "对方的城市");
  const kmText = cleanText(document.querySelector(".dist-km")?.textContent, "");
  return {
    from,
    to,
    km: kmText,
    fromName: names[0] || "你",
    toName: names[1] || "TA",
  };
};

const launchDistanceDanmaku = (text) => {
  const value = String(text || "").trim();
  if (!value) return;
  const node = document.createElement("div");
  node.className = "quick-danmaku quick-danmaku-distance";
  node.dataset.danmakuClone = "1";
  node.dataset.interactionId = `distance-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  node.setAttribute("role", "status");
  node.textContent = value;
  document.body.appendChild(node);
};

const pickDistanceLine = () => {
  const data = getDistanceData();
  if (!data.km) return "距离还在路上，等城市填好就能算出来啦。";
  const index = nextLineIndex % distanceLines.length;
  nextLineIndex = (nextLineIndex + 1) % distanceLines.length;
  return distanceLines[index](data);
};

const playDistanceFeedback = (distance) => {
  distance.classList.remove("distance-tapped");
  void distance.offsetWidth;
  distance.classList.add("distance-tapped");
  window.setTimeout(() => distance.classList.remove("distance-tapped"), 760);
};

const prepareDistance = () => {
  document.querySelectorAll(".weather-distance").forEach((distance) => {
    distance.setAttribute("role", "button");
    distance.setAttribute("tabindex", "0");
    distance.setAttribute("title", "点一下看看两地距离的小心事");
  });
};

const handleDistanceClick = (event) => {
  const distance = event.target.closest?.(".weather-distance");
  if (!distance) return;
  const now = Date.now();
  if (now - lastDistanceTapAt < DISTANCE_COOLDOWN_MS) return;
  lastDistanceTapAt = now;
  playDistanceFeedback(distance);
  launchDistanceDanmaku(pickDistanceLine());
};

const handleDistanceKeydown = (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const distance = event.target.closest?.(".weather-distance");
  if (!distance) return;
  event.preventDefault();
  const now = Date.now();
  if (now - lastDistanceTapAt < DISTANCE_COOLDOWN_MS) return;
  lastDistanceTapAt = now;
  playDistanceFeedback(distance);
  launchDistanceDanmaku(pickDistanceLine());
};

const observeDistance = () => {
  prepareDistance();
  const observer = new MutationObserver(prepareDistance);
  observer.observe(document.body, { childList: true, subtree: true });
  document.addEventListener("click", handleDistanceClick);
  document.addEventListener("keydown", handleDistanceKeydown);
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", observeDistance, { once: true });
} else {
  observeDistance();
}
