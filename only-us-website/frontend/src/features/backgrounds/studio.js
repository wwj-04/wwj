const CACHE_VERSION_KEY = "loveBackgroundStudioCompact:v2";

const clearBackgroundListCacheOnce = () => {
  if (localStorage.getItem(CACHE_VERSION_KEY) === "1") return;
  for (let index = localStorage.length - 1; index >= 0; index -= 1) {
    const key = localStorage.key(index);
    if (key?.startsWith("loveBackgroundCache:")) localStorage.removeItem(key);
  }
  localStorage.setItem(CACHE_VERSION_KEY, "1");
};

const tidyBackgroundStudio = () => {
  document.querySelectorAll(".background-job-note.failed").forEach((node) => node.remove());
  document.querySelectorAll(".background-upload-tile").forEach((node) => {
    for (const child of [...node.childNodes]) {
      if (child.nodeType === Node.TEXT_NODE && child.textContent?.includes("上传参考图")) {
        child.textContent = "上传 1 张参考图";
      }
    }
  });
  document.querySelectorAll(".background-result-grid").forEach((grid) => {
    [...grid.querySelectorAll("figure")].forEach((figure, index) => {
      figure.hidden = index >= 4;
    });
  });
};

const observeBackgroundStudio = () => {
  clearBackgroundListCacheOnce();
  tidyBackgroundStudio();
  const observer = new MutationObserver(tidyBackgroundStudio);
  observer.observe(document.body, { childList: true, subtree: true });
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", observeBackgroundStudio, { once: true });
} else {
  observeBackgroundStudio();
}
