import {
  apiFetch,
  apiUrl,
  bindSheetClose,
  escapeHtml,
  getRecentRooms,
  saveRecentRoom,
  showToast,
} from "./common.js";
import { uiIcon } from "./icons.js";

// Inject inline SVG icons
document.getElementById("portal-crest").innerHTML = uiIcon("clocktower", 30);
document.getElementById("ico-join-btn").innerHTML = uiIcon("users", 18);
document.getElementById("ico-board-btn").innerHTML = uiIcon("tv", 17);
document.getElementById("ico-vote-offline").innerHTML = uiIcon("hand", 20);
document.getElementById("ico-vote-phone").innerHTML = uiIcon("idcard", 20);
document.getElementById("ico-more-chev").innerHTML = uiIcon("chevron", 15);
document.getElementById("ico-create-btn").innerHTML = uiIcon("grimoire", 18);
document.getElementById("ico-recover-btn").innerHTML = uiIcon("key", 18);
document.getElementById("btn-open-upload").innerHTML = uiIcon("upload", 18);
document.getElementById("ico-upload-title").innerHTML = uiIcon("upload", 18);
document.getElementById("btn-close-upload").innerHTML = uiIcon("close", 18);

let selectedVoteMode = "offline";
let scriptsCache = [];

function switchMode(mode) {
  document.querySelectorAll(".seg-btn[data-mode]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === mode);
  });
  document.querySelectorAll(".mode-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.dataset.panel !== mode);
  });
}

document.querySelectorAll(".seg-btn[data-mode]").forEach((btn) => {
  btn.addEventListener("click", () => switchMode(btn.dataset.mode));
});

document.querySelectorAll(".vote-mode-card").forEach((card) => {
  card.addEventListener("click", () => {
    selectedVoteMode = card.dataset.vote;
    document.querySelectorAll(".vote-mode-card").forEach((c) => {
      c.classList.toggle("active", c.dataset.vote === selectedVoteMode);
    });
  });
});

// Auto uppercase room code inputs
["join-code", "recover-code"].forEach((id) => {
  const el = document.getElementById(id);
  el.addEventListener("input", () => {
    el.value = el.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
  });
});

function renderRecentRooms() {
  const list = getRecentRooms();
  const bar = document.getElementById("recent-bar");
  const scroll = document.getElementById("recent-scroll");
  if (!list.length) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  scroll.innerHTML = list
    .map((item) => {
      const icon = item.role === "st" ? uiIcon("grimoire", 13) : item.role === "board" ? uiIcon("tv", 13) : uiIcon("users", 13);
      const roleText = item.role === "st" ? "说书人" : item.role === "board" ? "大屏" : "玩家";
      const targetPath =
        item.role === "st"
          ? `/r/${item.code}/st`
          : item.role === "board"
          ? `/r/${item.code}/board`
          : `/r/${item.code}/play`;
      return `
        <button type="button" class="recent-pill" data-href="${escapeHtml(apiUrl(targetPath))}">
          ${icon}
          <strong class="mono">${escapeHtml(item.code)}</strong>
          <span class="muted" style="font-size:11px;">${roleText}</span>
        </button>
      `;
    })
    .join("");
  scroll.querySelectorAll(".recent-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      window.location.href = btn.dataset.href;
    });
  });
}

async function loadScripts(selectId = null) {
  const sel = document.getElementById("script-select");
  try {
    const data = await apiFetch("/api/v1/scripts");
    scriptsCache = data.scripts || [];
    sel.innerHTML = "";
    for (const s of scriptsCache) {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = `${s.name}（${s.role_count} 角色）`;
      sel.appendChild(opt);
    }
    if (selectId) sel.value = selectId;
  } catch (err) {
    showToast(err.message);
  }
}

document.getElementById("join-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const code = document.getElementById("join-code").value.trim().toUpperCase();
  if (!code) return;
  saveRecentRoom({ code, role: "player" });
  window.location.href = apiUrl(`/r/${encodeURIComponent(code)}/play`);
});

document.getElementById("open-board-btn").addEventListener("click", () => {
  const code = document.getElementById("join-code").value.trim().toUpperCase();
  if (!code) {
    showToast("请先输入 6 位房间码");
    document.getElementById("join-code").focus();
    return;
  }
  saveRecentRoom({ code, role: "board" });
  window.location.href = apiUrl(`/r/${encodeURIComponent(code)}/board`);
});

document.getElementById("create-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const scriptId = document.getElementById("script-select").value || "trouble_brewing";
    const body = {
      script_id: scriptId,
      vote_mode: selectedVoteMode,
      st_password: document.getElementById("st-password").value || null,
      reveal_on_end: document.getElementById("reveal-on-end").checked,
    };
    const res = await apiFetch("/api/v1/rooms", {
      method: "POST",
      body: JSON.stringify(body),
    });
    const scriptMeta = scriptsCache.find((x) => x.id === scriptId);
    localStorage.setItem(`botc.st.${res.code}`, res.st_token);
    saveRecentRoom({ code: res.code, role: "st", scriptName: scriptMeta?.name || "" });
    window.location.href = apiUrl(`/r/${res.code}/st#token=${encodeURIComponent(res.st_token)}`);
  } catch (err) {
    showToast(err.message);
  }
});

document.getElementById("recover-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = document.getElementById("recover-code").value.trim().toUpperCase();
  const password = document.getElementById("recover-password").value;
  if (!code) return;
  if (!password) {
    if (localStorage.getItem(`botc.st.${code}`)) {
      saveRecentRoom({ code, role: "st" });
      window.location.href = apiUrl(`/r/${encodeURIComponent(code)}/st`);
      return;
    }
    showToast("请输入说书人口令");
    return;
  }
  try {
    const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(code)}/st/login`, {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    localStorage.setItem(`botc.st.${code}`, res.st_token);
    saveRecentRoom({ code, role: "st" });
    window.location.href = apiUrl(`/r/${encodeURIComponent(code)}/st#token=${encodeURIComponent(res.st_token)}`);
  } catch (err) {
    showToast(err.message);
  }
});

// Custom script upload modal
const uploadModal = document.getElementById("upload-modal");
const closeUpload = () => uploadModal.classList.add("hidden");
bindSheetClose(uploadModal, closeUpload);
document.getElementById("btn-open-upload").addEventListener("click", () => {
  uploadModal.classList.remove("hidden");
});
document.getElementById("btn-close-upload").addEventListener("click", closeUpload);
document.getElementById("btn-cancel-upload").addEventListener("click", closeUpload);

document.getElementById("custom-script-file").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const text = await file.text();
  document.getElementById("custom-script-json").value = text;
  const idInput = document.getElementById("custom-script-id");
  if (!idInput.value.trim()) {
    idInput.value = file.name.replace(/\.json$/i, "").toLowerCase().replace(/[^a-z0-9_-]/g, "_");
  }
});

document.getElementById("btn-submit-upload").addEventListener("click", async () => {
  const raw = document.getElementById("custom-script-json").value.trim();
  const sid = document.getElementById("custom-script-id").value.trim();
  if (!raw) {
    showToast("请先选择文件或粘贴剧本 JSON");
    return;
  }
  try {
    const query = sid ? `?script_id=${encodeURIComponent(sid)}` : "";
    const res = await fetch(apiUrl(`/api/v1/scripts${query}`), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: raw,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "上传失败");
    showToast(`已加载剧本：${data.name}（${data.role_count} 角色）`);
    closeUpload();
    await loadScripts(data.id);
  } catch (err) {
    showToast(err.message);
  }
});

renderRecentRooms();
loadScripts();
