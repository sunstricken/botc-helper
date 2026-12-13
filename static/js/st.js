import {
  apiFetch,
  apiUrl,
  createRoomSocket,
  escapeHtml,
  phaseLabel,
  showToast,
  teamBadgeClass,
  teamLabel,
} from "./common.js";

const code = window.BOTC.code;
const TOKEN_KEY = `botc.st.${code}`;

// Read token from URL fragment and immediately strip it from browser URL
if (window.location.hash && window.location.hash.includes("token=")) {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const tok = params.get("token");
  if (tok) {
    localStorage.setItem(TOKEN_KEY, tok);
  }
  history.replaceState(null, "", window.location.pathname + window.location.search);
}

let socket = null;
let latestView = null;
let selectedBase = "";

function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === name);
  });
  ["grimoire", "night", "day", "share"].forEach((t) => {
    document.getElementById(`tab-${t}`).classList.toggle("hidden", t !== name);
  });
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

async function loadCandidates() {
  try {
    const data = await apiFetch("/api/v1/net/candidates");
    const sel = document.getElementById("st-base-select");
    sel.innerHTML = "";
    for (const c of data.candidates) {
      const opt = document.createElement("option");
      opt.value = c;
      opt.textContent = c;
      sel.appendChild(opt);
    }
    selectedBase = data.candidates[0] || "";
    updateShareUrls();
  } catch (_) {}
}

function updateShareUrls() {
  const base = selectedBase || window.location.origin + (window.BOTC.base || "");
  document.getElementById("st-play-url").value = `${base}/r/${code}/play`;
  document.getElementById("st-board-url").value = `${base}/r/${code}/board`;
  const qrUrl = apiUrl(
    `/api/v1/rooms/${encodeURIComponent(code)}/qr?target=play&base=${encodeURIComponent(base)}`
  );
  document.getElementById("st-qr-img").src = qrUrl;
}

document.getElementById("st-base-select").addEventListener("change", (e) => {
  selectedBase = e.target.value;
  updateShareUrls();
});

document.getElementById("copy-play-url").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(document.getElementById("st-play-url").value);
    showToast("已复制玩家链接");
  } catch (_) {}
});

document.getElementById("copy-board-url").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(document.getElementById("st-board-url").value);
    showToast("已复制大屏链接");
  } catch (_) {}
});

async function act(action, payload = {}) {
  try {
    await socket.sendAction(action, payload);
  } catch (err) {
    showToast(err.message);
  }
}

function renderBluffsAndRH(view) {
  const roles = view.script.roles || [];
  const goodRoles = roles.filter((r) => r.team === "townsfolk" || r.team === "outsider");
  const bluffsRow = document.getElementById("st-bluffs-row");
  const canEditSetup = view.phase === "lobby" || view.phase === "setup";

  bluffsRow.innerHTML = [0, 1, 2]
    .map((idx) => {
      const val = view.bluffs[idx] || "";
      return `
        <select class="bluff-sel" data-idx="${idx}" style="flex:1; min-width:95px;" ${canEditSetup ? "" : "disabled"}>
          <option value="">-- 伪装${idx + 1} --</option>
          ${goodRoles
            .map(
              (r) =>
                `<option value="${r.id}" ${val === r.id ? "selected" : ""}>${escapeHtml(r.name)}</option>`
            )
            .join("")}
        </select>
      `;
    })
    .join("");

  bluffsRow.querySelectorAll(".bluff-sel").forEach((sel) => {
    sel.addEventListener("change", () => {
      const next = [...bluffsRow.querySelectorAll(".bluff-sel")]
        .map((s) => s.value)
        .filter(Boolean);
      act("set_bluffs", { bluffs: next });
    });
  });

  const rhSel = document.getElementById("st-rh-select");
  rhSel.innerHTML = `<option value="">无红鲱鱼</option>` +
    view.seats
      .map(
        (s) =>
          `<option value="${s.seat_num}" ${view.red_herring_seat === s.seat_num ? "selected" : ""}>${s.seat_num}号 ${escapeHtml(s.name)}</option>`
      )
      .join("");
}

document.getElementById("st-rh-select").addEventListener("change", (e) => {
  const val = e.target.value ? Number(e.target.value) : null;
  act("set_red_herring", { seat_num: val });
});

function renderSeats(view) {
  const tbody = document.getElementById("st-seats-tbody");
  const roles = view.script.roles || [];
  const townsfolk = roles.filter((r) => r.team === "townsfolk");
  const canEditSetup = view.phase === "lobby" || view.phase === "setup";

  tbody.innerHTML = view.seats
    .map((s, idx) => {
      const roleSelect = canEditSetup
        ? `<select class="seat-role-sel" data-seat="${s.seat_num}" style="min-width:115px;">
            <option value="">-- 未分配 --</option>
            ${roles
              .map(
                (r) =>
                  `<option value="${r.id}" ${s.role_id === r.id ? "selected" : ""}>${escapeHtml(r.name)} (${teamLabel(r.team)})</option>`
              )
              .join("")}
          </select>`
        : `<span class="badge ${teamBadgeClass(s.team)}">${escapeHtml(s.role_name || "未分配")}</span>`;

      const drunkFakeSelect =
        s.role_id === "drunk" && canEditSetup
          ? `<select class="drunk-fake-sel" data-seat="${s.seat_num}" style="margin-top:4px; font-size:12px;">
              ${townsfolk
                .map(
                  (r) =>
                    `<option value="${r.id}" ${s.apparent_role_id === r.id ? "selected" : ""}>以为: ${escapeHtml(r.name)}</option>`
                )
                .join("")}
            </select>`
          : s.role_id === "drunk"
          ? `<div class="muted">以为：${escapeHtml(s.apparent_role_name)}</div>`
          : "";

      const remindersHtml = (s.reminders || [])
        .map(
          (rem) =>
            `<span class="badge warn" style="margin:2px;">${escapeHtml(rem.label)}</span>`
        )
        .join("");

      const statusText = `${s.alive ? "存活" : "死亡"}${!s.alive ? (s.ghost_vote_used ? "·无票" : "·有票") : ""}`;

      return `
        <tr>
          <td><strong>#${s.seat_num}</strong></td>
          <td>
            <div>${escapeHtml(s.name)}</div>
            <div class="muted" style="font-size:11px;">${s.bound ? (s.online ? "在线" : "离线") : "未绑定"}</div>
          </td>
          <td>${roleSelect}${drunkFakeSelect}</td>
          <td>
            <span class="badge ${s.alive ? "ok" : "dead"}">${statusText}</span>
          </td>
          <td>${remindersHtml || '<span class="muted">无</span>'}</td>
          <td>
            <div class="row">
              ${view.phase === "lobby" && idx > 0 ? `<button class="secondary sm move-up" data-seat="${s.seat_num}">↑</button>` : ""}
              ${view.phase === "lobby" && idx < view.seats.length - 1 ? `<button class="secondary sm move-down" data-seat="${s.seat_num}">↓</button>` : ""}
              ${s.bound ? `<button class="warn sm unbind-btn" data-seat="${s.seat_num}">解绑</button>` : ""}
              ${view.phase === "lobby" ? `<button class="secondary sm remove-btn" data-seat="${s.seat_num}">删除</button>` : ""}
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll(".seat-role-sel").forEach((sel) => {
    sel.addEventListener("change", () => {
      act("set_role", { seat_num: Number(sel.dataset.seat), role_id: sel.value || null });
    });
  });

  tbody.querySelectorAll(".drunk-fake-sel").forEach((sel) => {
    sel.addEventListener("change", () => {
      act("set_drunk_fake", {
        seat_num: Number(sel.dataset.seat),
        apparent_role_id: sel.value,
      });
    });
  });

  tbody.querySelectorAll(".move-up").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sn = Number(btn.dataset.seat);
      const order = latestView.seats.map((x) => x.seat_num);
      const i = order.indexOf(sn);
      if (i > 0) {
        [order[i - 1], order[i]] = [order[i], order[i - 1]];
        act("reorder_seats", { order });
      }
    });
  });

  tbody.querySelectorAll(".move-down").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sn = Number(btn.dataset.seat);
      const order = latestView.seats.map((x) => x.seat_num);
      const i = order.indexOf(sn);
      if (i >= 0 && i < order.length - 1) {
        [order[i], order[i + 1]] = [order[i + 1], order[i]];
        act("reorder_seats", { order });
      }
    });
  });

  tbody.querySelectorAll(".unbind-btn").forEach((btn) => {
    btn.addEventListener("click", () => act("unbind_seat", { seat_num: Number(btn.dataset.seat) }));
  });

  tbody.querySelectorAll(".remove-btn").forEach((btn) => {
    btn.addEventListener("click", () => act("remove_seat", { seat_num: Number(btn.dataset.seat) }));
  });
}

function render(view) {
  latestView = view;
  document.getElementById("st-auth-card").classList.add("hidden");
  document.getElementById("st-main").classList.remove("hidden");

  document.getElementById("st-code").textContent = view.code;
  document.getElementById("st-meta").textContent = `剧本：${view.script.name} · ${view.seats.length}人 · 投票：${view.settings.vote_mode === "phone" ? "手机投票" : "线下举手"}`;
  document.getElementById("st-phase").textContent = phaseLabel(view.phase, view.day_num, view.night_num);
  document.getElementById("st-reveal-toggle").checked = !!view.settings.reveal_on_end;

  const warnEl = document.getElementById("st-warnings");
  if (view.setup_warnings && view.setup_warnings.length > 0) {
    warnEl.classList.remove("hidden");
    warnEl.innerHTML = `<strong>配牌提示：</strong>` + view.setup_warnings.map((w) => `<div>• ${escapeHtml(w)}</div>`).join("");
  } else {
    warnEl.classList.add("hidden");
  }

  renderBluffsAndRH(view);
  renderSeats(view);

  const logsEl = document.getElementById("st-logs");
  logsEl.innerHTML = (view.logs || [])
    .slice()
    .reverse()
    .map(
      (l) =>
        `<div style="padding:4px 0; border-bottom:1px solid var(--border);"><span class="badge">${escapeHtml(l.round_label)}</span> ${escapeHtml(l.text)}</div>`
    )
    .join("");
}

document.getElementById("btn-auto-setup").addEventListener("click", () => act("auto_setup", {}));
document.getElementById("btn-deal").addEventListener("click", () => act("deal", {}));
document.getElementById("btn-add-seat").addEventListener("click", () => act("add_seat", {}));
document.getElementById("st-reveal-toggle").addEventListener("change", (e) => {
  act("update_settings", { reveal_on_end: e.target.checked });
});

function startSocket() {
  if (socket) socket.close();
  socket = createRoomSocket({
    code,
    role: "st",
    getToken,
    onState: render,
    onStatus: (text) => {
      document.getElementById("st-ws").textContent = text;
    },
    onAuthError: (msg) => {
      localStorage.removeItem(TOKEN_KEY);
      document.getElementById("st-main").classList.add("hidden");
      document.getElementById("st-auth-card").classList.remove("hidden");
      showToast(msg);
    },
  });
}

document.getElementById("st-login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const password = document.getElementById("st-pw-input").value;
  try {
    const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(code)}/st/login`, {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    localStorage.setItem(TOKEN_KEY, res.st_token);
    startSocket();
  } catch (err) {
    showToast(err.message);
  }
});

loadCandidates();
if (getToken()) {
  startSocket();
} else {
  document.getElementById("st-auth-card").classList.remove("hidden");
}
