const nativeFetch = window.fetch.bind(window);
const pendingGets = new Map();
const recentGets = new Map();
const DEFAULT_GET_TTL_MS = 2500;

const ttlFor = (pathname) => {
  if (pathname.startsWith('/api/home-boards') || pathname.startsWith('/api/messages')) return 4000;
  if (pathname.startsWith('/api/interactions/counts')) return 8000;
  if (pathname.startsWith('/api/interactions')) return 3000;
  if (pathname.startsWith('/api/checkins/mutual')) return 5000;
  if (pathname.startsWith('/api/reminders')) return 10000;
  if (pathname.startsWith('/api/push/config')) return 60000;
  if (pathname.includes('presence') || pathname.includes('online')) return 10000;
  return DEFAULT_GET_TTL_MS;
};

const requestDetails = (input, init = {}) => {
  const request = input instanceof Request ? input : null;
  const url = new URL(request?.url || String(input), window.location.origin);
  const method = String(init.method || request?.method || "GET").toUpperCase();
  const headers = new Headers(request?.headers || {});
  new Headers(init.headers || {}).forEach((value, key) => headers.set(key, value));
  return { url, method, headers };
};

const cacheKey = ({ url, headers }) => [
  url.href,
  headers.get("X-Space-Id") || "",
  headers.get("Authorization") || "",
].join("|");

const clearExpired = () => {
  const now = Date.now();
  for (const [key, item] of recentGets) {
    if (now - item.savedAt > item.ttl) recentGets.delete(key);
  }
};

window.fetch = async (input, init = {}) => {
  const details = requestDetails(input, init);
  const isApiGet = details.method === "GET"
    && details.url.origin === window.location.origin
    && details.url.pathname.startsWith("/api/")
    && details.url.pathname !== "/api/weather"
    && details.url.pathname !== "/api/backgrounds";

  if (!isApiGet) {
    if (details.method !== "GET" && details.url.pathname.startsWith("/api/")) {
      recentGets.clear();
    }
    return nativeFetch(input, init);
  }

  clearExpired();
  const key = cacheKey(details);
  const ttl = ttlFor(details.url.pathname);
  const recent = recentGets.get(key);
  if (recent && Date.now() - recent.savedAt <= recent.ttl) return recent.response.clone();

  if (!pendingGets.has(key)) {
    pendingGets.set(key, nativeFetch(input, init).then((response) => {
      if (response.ok) {
        recentGets.set(key, { savedAt: Date.now(), ttl, response: response.clone() });
      }
      return response;
    }).finally(() => pendingGets.delete(key)));
  }

  return (await pendingGets.get(key)).clone();
};
