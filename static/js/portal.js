import { apiFetch, apiUrl, showToast } from "./common.js";

async function loadScripts() {
  const sel = document.getElementById("script-select");
  try {
    const data = await apiFetch("/api/v1/scripts");
    sel.innerHTML = "";
    for (const s of data.scripts) {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = `${s.name} (${s.role_count} 角色)`;
      sel.appendChild(opt);
    }
  } catch (err) {
    showToast(err.message);
  }
}

document.getElementById("create-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = {
      script_id: document.getElementById("script-select").value || "trouble_brewing",
      vote_mode: document.getElementById("vote-mode").value,
      st_password: document.getElementById("st-password").value || null,
      reveal_on_end: document.getElementById("reveal-on-end").checked,
    };
    const res = await apiFetch("/api/v1/rooms", {
      method: "POST",
      body: JSON.stringify(body),
    });
    localStorage.setItem(`botc.st.${res.code}`, res.st_token);
    window.location.href = apiUrl(`/r/${res.code}/st#token=${encodeURIComponent(res.st_token)}`);
  } catch (err) {
    showToast(err.message);
  }
});

document.getElementById("join-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const code = document.getElementById("join-code").value.trim().toUpperCase();
  if (!code) return;
  window.location.href = apiUrl(`/r/${encodeURIComponent(code)}/play`);
});

document.getElementById("recover-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = document.getElementById("recover-code").value.trim().toUpperCase();
  const password = document.getElementById("recover-password").value;
  if (!code) return;
  if (!password) {
    if (localStorage.getItem(`botc.st.${code}`)) {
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
    window.location.href = apiUrl(`/r/${encodeURIComponent(code)}/st#token=${encodeURIComponent(res.st_token)}`);
  } catch (err) {
    showToast(err.message);
  }
});

document.getElementById("board-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const code = document.getElementById("board-code").value.trim().toUpperCase();
  if (!code) return;
  window.location.href = apiUrl(`/r/${encodeURIComponent(code)}/board`);
});

loadScripts();
