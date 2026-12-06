const nativePrompt = window.prompt.bind(window);

function readSession() {
  try {
    const auth = JSON.parse(localStorage.getItem("loveUser") || "null");
    const space = JSON.parse(localStorage.getItem("loveSpace") || "null");
    if (!auth?.token || !space?.id) return null;
    return { auth, space };
  } catch {
    return null;
  }
}

function ownName(session) {
  const identity = session.auth.user?.identity || session.space.identity || session.space.my_identity;
  return identity === "female"
    ? session.space.female_name || session.auth.user?.name || ""
    : session.space.male_name || session.auth.user?.name || "";
}

async function saveNickname(input, button, status) {
  const session = readSession();
  const displayName = input.value.trim();
  if (!session || !displayName) {
    status.textContent = displayName ? "登录状态已失效，请刷新后重试" : "请先填写昵称";
    return;
  }

  button.disabled = true;
  status.textContent = "正在修改...";
  try {
    const response = await fetch(`/api/spaces/${session.space.id}/profile`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${session.auth.token}`,
        "X-Space-Id": String(session.space.id),
      },
      body: JSON.stringify({ display_name: displayName }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "修改失败");
    localStorage.setItem("loveSpace", JSON.stringify(data));
    status.textContent = "昵称已修改，正在刷新...";
    window.setTimeout(() => window.location.reload(), 550);
  } catch (error) {
    status.textContent = error.message || "修改失败，请稍后再试";
    button.disabled = false;
  }
}

function addNicknameEditor(form) {
  if (form.querySelector(".profile-nickname-editor")) return;
  const session = readSession();
  if (!session) return;

  const field = document.createElement("div");
  field.className = "profile-nickname-editor";
  field.innerHTML = `
    <label>
      <span>我的昵称</span>
      <input maxlength="40" autocomplete="nickname" placeholder="填写自己的昵称">
    </label>
    <button type="button">修改名字</button>
    <small role="status" aria-live="polite"></small>
  `;
  const input = field.querySelector("input");
  const button = field.querySelector("button");
  const status = field.querySelector("small");
  input.value = ownName(session);
  button.addEventListener("click", () => saveNickname(input, button, status));
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    saveNickname(input, button, status);
  });

  form.querySelector(".space-profile-actions")?.after(field);
}

function closeInviteDialog() {
  document.querySelector(".invite-copy-overlay")?.remove();
}

function showInviteDialog(value) {
  closeInviteDialog();
  const overlay = document.createElement("div");
  overlay.className = "soft-modal invite-copy-overlay";
  overlay.innerHTML = `
    <section class="soft-modal-card invite-copy-dialog" role="dialog" aria-modal="true" aria-labelledby="invite-copy-title">
      <button class="soft-modal-close" type="button" aria-label="关闭">×</button>
      <span>Only us</span>
      <h3 id="invite-copy-title">邀请另一半</h3>
      <p>复制下面的邀请信息发给对方，打开链接后邀请码会自动填写。</p>
      <textarea readonly rows="5"></textarea>
      <div class="invite-copy-actions">
        <small role="status" aria-live="polite">邀请信息已准备好</small>
        <button class="invite-copy-button" type="button">复制</button>
      </div>
    </section>
  `;
  const dialog = overlay.querySelector(".invite-copy-dialog");
  const textarea = overlay.querySelector("textarea");
  const status = overlay.querySelector("small");
  const copyButton = overlay.querySelector(".invite-copy-button");
  textarea.value = value;

  overlay.addEventListener("click", closeInviteDialog);
  dialog.addEventListener("click", (event) => event.stopPropagation());
  overlay.querySelector(".soft-modal-close").addEventListener("click", closeInviteDialog);
  copyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(value);
      copyButton.textContent = "已复制";
      status.textContent = "现在可以直接发给对方了";
    } catch {
      textarea.focus();
      textarea.select();
      document.execCommand("copy");
      copyButton.textContent = "已复制";
      status.textContent = "现在可以直接发给对方了";
    }
  });
  document.body.appendChild(overlay);
  copyButton.focus();
}

window.prompt = (message, defaultValue = "") => {
  if (message === "邀请链接") {
    showInviteDialog(String(defaultValue || ""));
    return null;
  }
  return nativePrompt(message, defaultValue);
};

function scan(root = document) {
  root.querySelectorAll?.(".space-profile-modal").forEach(addNicknameEditor);
}

scan();
new MutationObserver((mutations) => {
  for (const mutation of mutations) {
    for (const node of mutation.addedNodes) {
      if (!(node instanceof HTMLElement)) continue;
      if (node.matches(".space-profile-modal")) addNicknameEditor(node);
      else scan(node);
    }
  }
}).observe(document.body, { childList: true, subtree: true });
