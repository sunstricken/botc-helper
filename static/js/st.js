import { renderTownSquareRing } from "./circle.js";
import {
  apiFetch,
  apiUrl,
  bindSheetClose,
  computeExpectedCounts,
  copyText,
  createRoomSocket,
  escapeHtml,
  phaseLabel,
  removeRecentRoom,
  saveRecentRoom,
  showToast,
  teamBadgeClass,
  teamLabel,
} from "./common.js";
import { roleIcon, uiIcon } from "./icons.js";

const code = window.BOTC.code;
const TOKEN_KEY = `botc.st.${code}`;

// Read token from URL fragment and immediately strip it from browser URL
if (window.location.hash && window.location.hash.includes("token=")) {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const tok = params.get("token");
  if (tok) localStorage.setItem(TOKEN_KEY, tok);
  history.replaceState(null, "", window.location.pathname + window.location.search);
}

const BASE_REMINDERS = [
  { label: "中毒", role_id: "poisoner", single_round: false },
  { label: "醉酒", role_id: "custom", single_round: false },
  { label: "死亡", role_id: "imp", single_round: true },
  { label: "已用技能", role_id: "custom", single_round: false },
];

const MISLED_ROLE_META = {
  drunk: { label: "酒鬼以为的镇民角色", teams: ["townsfolk"] },
  lunatic: { label: "疯子以为的恶魔角色", teams: ["demon"] },
  marionette: { label: "提线木偶以为的善良角色", teams: ["townsfolk", "outsider"] },
};

function scriptHasRole(view, roleId) {
  return Boolean(view?.script?.roles?.some((r) => r.id === roleId));
}

function buildPresetReminders(view) {
  const out = [];
  const seen = new Set();
  const push = (label, role_id, single_round = false) => {
    const clean = String(label || "").trim();
    if (!clean) return;
    const key = `${role_id}:${clean}`;
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ label: clean, role_id, single_round });
  };
  const roleMap = new Map(((view.script && view.script.roles) || []).map((r) => [r.id, r]));
  // 1) In-play roles' reminders first
  for (const s of view.seats || []) {
    const r = roleMap.get(s.role_id);
    if (!r) continue;
    for (const lbl of r.reminders || []) {
      const sr = lbl === "死亡" || lbl === "今日处决" || lbl === "被保护" || lbl === "攻击";
      push(lbl, r.id, sr);
    }
  }
  // 2) Enabled Fabled / Loric reminders
  for (const sp of [...(view.fabled || []), ...(view.loric || [])]) {
    const full = [
      ...((view.catalog_specials && view.catalog_specials.fabled) || []),
      ...((view.catalog_specials && view.catalog_specials.loric) || []),
    ].find((x) => x.id === sp.id);
    for (const lbl of (full && full.reminders) || []) {
      push(lbl, sp.id, false);
    }
  }
  // 3) Remaining script roles' reminders
  for (const r of (view.script && view.script.roles) || []) {
    for (const lbl of r.reminders || []) {
      const sr = lbl === "死亡" || lbl === "今日处决" || lbl === "被保护";
      push(lbl, r.id, sr);
    }
  }
  // 4) Generic fallback reminders
  for (const b of BASE_REMINDERS) {
    if (!out.some((x) => x.label === b.label)) {
      push(b.label, b.role_id, b.single_round);
    }
  }
  return out.slice(0, 18);
}

const PRIVATE_CARD_TEMPLATES = [
  { label: "你是…", text: "你是：" },
  { label: "该玩家是…", text: "该玩家是：" },
  { label: "不在场角色", text: "这些角色不在场：" },
  { label: "被能力选中", text: "这个能力选择了你：" },
];

let socket = null;
let latestView = null;
let selectedBase = "";
let viewMode = "circle"; // "circle" | "list"
let activeMobilePane = "board"; // "board" | "dock"
let inspectedSeatNum = null;
let daySubTab = "nom"; // "nom" | "exec" | "end"
let offlineVoteYes = new Set();
let nightDraftKey = "";
let nightDraftText = "";
let nightDraftMode = "default"; // "true" | "false" | "alt"
let nightDraftStepId = "";
let nightManualChoices = [];
let nightBounceTarget = "";
let nightIncludeGrimoire = null;
let nomForce = false;
let stScriptTab = "roles"; // "roles" | "first" | "other"
let availableScripts = [];
let rotationDeg = localStorage.getItem("botc.st.rotate") === "180" ? 180 : 0;
let stTimerHandle = null;

// Inject static header/nav icons
document.getElementById("btn-undo").innerHTML = uiIcon("undo", 18);
document.getElementById("btn-redo").innerHTML = uiIcon("redo", 18);
document.getElementById("btn-rotate-board").innerHTML = uiIcon("rotate", 18);
document.getElementById("btn-rotate-board").classList.toggle("active", rotationDeg === 180);
document.getElementById("btn-privacy-mask").innerHTML = uiIcon("eyeOff", 18);
document.getElementById("st-privacy-ico").innerHTML = uiIcon("eyeOff", 48);
document.getElementById("btn-toggle-view").innerHTML = uiIcon("list", 18);
document.getElementById("btn-open-script").innerHTML = uiIcon("book", 18);
document.getElementById("btn-open-qr").innerHTML = uiIcon("qr", 18);
document.getElementById("btn-open-settings").innerHTML = uiIcon("settings", 18);
document.getElementById("btn-open-logs").innerHTML = uiIcon("scroll", 18);
document.getElementById("nav-ico-board").innerHTML = uiIcon("circle", 20);
document.getElementById("nav-ico-dock").innerHTML = uiIcon("grimoire", 20);
document.getElementById("seat-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("settings-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("logs-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("script-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("qr-modal-close").innerHTML = uiIcon("close", 18);
document.getElementById("dissolve-modal-close").innerHTML = uiIcon("close", 18);

function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

async function act(action, payload = {}) {
  try {
    await socket.sendAction(action, payload);
  } catch (err) {
    showToast(err.message);
  }
}

// Header controls
document.getElementById("st-code-chip").addEventListener("click", () => {
  copyText(code, `已复制房间码 ${code}`);
});

document.getElementById("btn-undo").addEventListener("click", () => {
  act("undo", {});
});
document.getElementById("btn-redo").addEventListener("click", () => {
  act("redo", {});
});

document.getElementById("btn-rotate-board").addEventListener("click", () => {
  rotationDeg = rotationDeg === 180 ? 0 : 180;
  localStorage.setItem("botc.st.rotate", String(rotationDeg));
  document.getElementById("btn-rotate-board").classList.toggle("active", rotationDeg === 180);
  if (latestView) renderBoard(latestView);
});

const privacyOverlay = document.getElementById("st-privacy-overlay");
document.getElementById("btn-privacy-mask").addEventListener("click", () => {
  privacyOverlay.classList.remove("hidden");
});
privacyOverlay.addEventListener("click", () => privacyOverlay.classList.add("hidden"));
privacyOverlay.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " " || e.key === "Escape") {
    privacyOverlay.classList.add("hidden");
  }
});

function formatRemaining(endsAt) {
  const diff = Math.max(0, Math.ceil(endsAt - Date.now() / 1000));
  const m = String(Math.floor(diff / 60)).padStart(2, "0");
  const s = String(diff % 60).padStart(2, "0");
  return { diff, text: `${m}:${s}` };
}

function updateStTimerDisplay() {
  const el = document.getElementById("d-timer-display");
  if (!el || !latestView) return;
  if (!latestView.timer_ends_at) {
    el.textContent = "未开启";
    return;
  }
  const { diff, text } = formatRemaining(latestView.timer_ends_at);
  el.textContent = diff > 0 ? `${latestView.timer_label || "倒计时"} ${text}` : "时间到！";
}

function startStTimerLoop() {
  if (stTimerHandle) clearInterval(stTimerHandle);
  stTimerHandle = setInterval(updateStTimerDisplay, 1000);
}
startStTimerLoop();

document.getElementById("btn-toggle-view").addEventListener("click", () => {
  viewMode = viewMode === "circle" ? "list" : "circle";
  document.getElementById("btn-toggle-view").innerHTML = uiIcon(
    viewMode === "circle" ? "list" : "circle",
    18
  );
  if (latestView) renderBoard(latestView);
});

// Mobile bottom nav
document.querySelectorAll("#st-mobile-nav .nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    activeMobilePane = btn.dataset.pane;
    syncMobilePane();
  });
});

function syncMobilePane() {
  document.querySelectorAll("#st-mobile-nav .nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.pane === activeMobilePane);
  });
  document.getElementById("pane-board").classList.toggle("mob-hidden", activeMobilePane !== "board");
  document.getElementById("pane-dock").classList.toggle("mob-hidden", activeMobilePane !== "dock");
}

// Modals & sheets setup
const seatSheet = document.getElementById("seat-sheet");
const settingsSheet = document.getElementById("settings-sheet");
const logsSheet = document.getElementById("logs-sheet");
const scriptSheet = document.getElementById("script-sheet");
const qrModal = document.getElementById("qr-modal");
const dissolveModal = document.getElementById("dissolve-modal");

const closeSeatSheet = () => {
  inspectedSeatNum = null;
  seatSheet.classList.add("hidden");
};
const closeSettingsSheet = () => settingsSheet.classList.add("hidden");
const closeLogsSheet = () => logsSheet.classList.add("hidden");
const closeScriptSheet = () => scriptSheet.classList.add("hidden");
const closeQrModal = () => qrModal.classList.add("hidden");
const closeDissolveModal = () => dissolveModal.classList.add("hidden");

bindSheetClose(seatSheet, closeSeatSheet);
bindSheetClose(settingsSheet, closeSettingsSheet);
bindSheetClose(logsSheet, closeLogsSheet);
bindSheetClose(scriptSheet, closeScriptSheet);
bindSheetClose(qrModal, closeQrModal);
bindSheetClose(dissolveModal, closeDissolveModal);

document.getElementById("seat-sheet-close").addEventListener("click", closeSeatSheet);
document.getElementById("settings-sheet-close").addEventListener("click", closeSettingsSheet);
document.getElementById("logs-sheet-close").addEventListener("click", closeLogsSheet);
document.getElementById("script-sheet-close").addEventListener("click", closeScriptSheet);
document.getElementById("qr-modal-close").addEventListener("click", closeQrModal);
document.getElementById("dissolve-modal-close").addEventListener("click", closeDissolveModal);
document.getElementById("dissolve-cancel-btn").addEventListener("click", closeDissolveModal);
document.getElementById("dissolve-exp-txt").addEventListener("click", () => downloadLog("text"));
document.getElementById("dissolve-exp-json").addEventListener("click", () => downloadLog("json"));

function showStRoomClosed(reason) {
  localStorage.removeItem(TOKEN_KEY);
  removeRecentRoom(code);
  closeSeatSheet();
  closeSettingsSheet();
  closeLogsSheet();
  closeScriptSheet();
  closeQrModal();
  closeDissolveModal();
  document.getElementById("st-main").classList.add("hidden");
  document.getElementById("st-mobile-nav").classList.add("hidden");
  document.getElementById("st-auth-card").classList.add("hidden");
  const reasonEl = document.getElementById("st-closed-reason");
  if (reasonEl) reasonEl.textContent = reason || "该房间已被解散或因长时间闲置自动销毁。";
  document.getElementById("st-closed-card").classList.remove("hidden");
}

function openDissolveModal() {
  const hasLogs = Boolean(latestView && Array.isArray(latestView.logs) && latestView.logs.length > 0);
  document.getElementById("dissolve-log-tip").classList.toggle("hidden", !hasLogs);
  dissolveModal.classList.remove("hidden");
}

document.getElementById("dissolve-confirm-btn").addEventListener("click", async () => {
  const btn = document.getElementById("dissolve-confirm-btn");
  const token = getToken();
  btn.disabled = true;
  try {
    await apiFetch(`/api/v1/rooms/${encodeURIComponent(code)}`, {
      method: "DELETE",
      headers: token ? { "X-ST-Token": token } : {},
    });
    if (socket) socket.close();
    showStRoomClosed("你已主动解散该房间，所有玩家与大屏已断开。");
    showToast("房间已解散");
  } catch (err) {
    showToast(err.message);
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("btn-open-script").addEventListener("click", () => {
  scriptSheet.classList.remove("hidden");
  if (latestView) renderScriptSheet(latestView);
});

document.getElementById("btn-open-qr").addEventListener("click", () => {
  qrModal.classList.remove("hidden");
  updateShareUrls();
});
document.getElementById("btn-open-settings").addEventListener("click", () => {
  settingsSheet.classList.remove("hidden");
  if (latestView) renderSettingsSheet(latestView);
});
document.getElementById("btn-open-logs").addEventListener("click", () => {
  logsSheet.classList.remove("hidden");
  if (latestView) renderLogsSheet(latestView);
});

// QR / LAN Base URL selector & scripts cache
async function loadAvailableScripts() {
  try {
    const data = await apiFetch("/api/v1/scripts");
    availableScripts = data.scripts || [];
  } catch (_) {}
}

async function loadCandidates() {
  try {
    const data = await apiFetch("/api/v1/net/candidates");
    const sel = document.getElementById("st-base-select");
    sel.innerHTML = "";
    for (const c of data.candidates || []) {
      const opt = document.createElement("option");
      opt.value = c;
      opt.textContent = c;
      sel.appendChild(opt);
    }
    selectedBase = (data.candidates && data.candidates[0]) || "";
    updateShareUrls();
  } catch (_) {}
}

function updateShareUrls() {
  const base = selectedBase || window.location.origin + (window.BOTC.base || "");
  document.getElementById("st-play-url").value = `${base}/r/${code}/play`;
  document.getElementById("st-board-url").value = `${base}/r/${code}/board`;
  document.getElementById("st-qr-img").src = apiUrl(
    `/api/v1/rooms/${encodeURIComponent(code)}/qr?target=play&base=${encodeURIComponent(base)}`
  );
}

document.getElementById("st-base-select").addEventListener("change", (e) => {
  selectedBase = e.target.value;
  updateShareUrls();
});
document.getElementById("copy-play-url").addEventListener("click", () => {
  copyText(document.getElementById("st-play-url").value, "已复制玩家入座链接");
});
document.getElementById("copy-board-url").addEventListener("click", () => {
  copyText(document.getElementById("st-board-url").value, "已复制公共大屏链接");
});
document.getElementById("open-board-url").addEventListener("click", () => {
  window.open(document.getElementById("st-board-url").value, "_blank");
});

// Export logs (keeps token in header, never in URL query string)
async function downloadLog(format) {
  try {
    const res = await fetch(
      apiUrl(`/api/v1/rooms/${encodeURIComponent(code)}/log?format=${format}`),
      { headers: { "X-ST-Token": getToken() || "" } }
    );
    if (!res.ok) throw new Error("导出失败");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `botc-${code}-log.${format === "text" ? "txt" : "json"}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(err.message);
  }
}
document.getElementById("btn-export-txt").addEventListener("click", () => downloadLog("text"));
document.getElementById("btn-export-json").addEventListener("click", () => downloadLog("json"));

function openSeatSheet(seatNum) {
  inspectedSeatNum = seatNum;
  seatSheet.classList.remove("hidden");
  if (latestView) renderSeatSheet(latestView);
}

// Determine current waking seat for highlighting on ring
function currentWakingSeat(view) {
  if (view.phase !== "night") return null;
  const step = (view.night_queue || [])[view.night_cursor];
  if (!step || step.done || step.kind !== "role") return null;
  return step.seat_num;
}

function renderAlertsStrip(view) {
  const strip = document.getElementById("st-alerts-strip");
  const items = [];
  const joinClean = (arr) => arr.map((x) => escapeHtml(String(x || "").replace(/。+$/, ""))).join("；");

  if (view.setup_warnings && view.setup_warnings.length > 0 && (view.phase === "lobby" || view.phase === "setup")) {
    items.push(`
      <div class="alert-bar">
        <span>${uiIcon("warn", 15)} <strong>配牌提示：</strong>${joinClean(view.setup_warnings)}</span>
      </div>
    `);
  }

  const specials = [...(view.fabled || []), ...(view.loric || [])];
  if (specials.length > 0) {
    items.push(`
      <div class="alert-bar gold">
        <span style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
          ${uiIcon("sparkles", 14)} <strong>生效规则：</strong>
          ${specials
            .map(
              (sp) => `<span class="badge ${sp.team === "loric" ? "loric" : "gold"}" title="${escapeHtml(sp.ability)}">${escapeHtml(sp.name)}（${teamLabel(sp.team)}）</span>`
            )
            .join("")}
        </span>
      </div>
    `);
  }

  const jinxes = (view.script && view.script.jinxes) || [];
  if (jinxes.length > 0) {
    items.push(`
      <details class="clean-details" style="padding:0 12px;">
        <summary style="padding:8px 0;">
          <span style="font-size:12px;">本剧本相克规则（${jinxes.length} 条）</span>
          <span class="badge warn" style="font-size:10px;">灯神</span>
        </summary>
        <div class="stack" style="gap:4px; padding-bottom:10px; font-size:12px;">
          ${jinxes
            .map(
              (j) => `<div class="muted"><strong>${escapeHtml(j.role1_name || j.role1)} + ${escapeHtml(j.role2_name || j.role2)}：</strong>${escapeHtml(j.reason)}</div>`
            )
            .join("")}
        </div>
      </details>
    `);
  }

  const sr = view.single_round_reminders || [];
  if (sr.length > 0 && (view.phase === "night" || view.phase === "dawn")) {
    items.push(`
      <div class="alert-bar gold">
        <span>${uiIcon("sparkles", 15)} <strong>单回合标记：</strong>${sr.map((r) => `${r.seat_num}号「${escapeHtml(r.label)}」`).join("、")}</span>
        <button type="button" id="btn-clear-sr" class="warn sm">一键清理</button>
      </div>
    `);
  }

  if (view.day_alerts && view.day_alerts.length > 0 && view.phase === "day") {
    items.push(`
      <div class="alert-bar">
        <span>${uiIcon("warn", 15)} ${joinClean(view.day_alerts)}</span>
      </div>
    `);
  }

  if (view.win_suggestion && view.phase !== "ended") {
    items.push(`
      <div class="alert-bar crimson">
        <span>${uiIcon("crown", 15)} <strong>胜负建议：</strong>${escapeHtml(view.win_suggestion.reason)}</span>
        <div class="row" style="gap:6px;">
          ${view.phase === "day" ? `<button type="button" id="btn-force-night" class="secondary sm">忽略建议，仍进入夜晚</button>` : ""}
          <button type="button" id="btn-accept-win" class="primary sm">确认结束游戏</button>
        </div>
      </div>
    `);
  }

  if (items.length === 0) {
    strip.classList.add("hidden");
    strip.innerHTML = "";
    return;
  }

  strip.classList.remove("hidden");
  strip.innerHTML = items.join("");

  const clr = document.getElementById("btn-clear-sr");
  if (clr) clr.addEventListener("click", () => act("clear_single_round_reminders", {}));
  const forceNightBtn = document.getElementById("btn-force-night");
  if (forceNightBtn) forceNightBtn.addEventListener("click", () => act("start_night", { force: true }));
  const winBtn = document.getElementById("btn-accept-win");
  if (winBtn) {
    winBtn.addEventListener("click", () =>
      act("end_game", {
        winner: view.win_suggestion.winner,
        reason: view.win_suggestion.reason,
      })
    );
  }
}

function renderRingCenter(view) {
  const n = view.seats.length;
  const aliveCount = view.seats.filter((s) => s.alive).length;
  const threshold = Math.max(1, Math.ceil(aliveCount / 2));

  if (view.phase === "lobby") {
    const dist = computeExpectedCounts(view.seats, view.script);
    const travText = dist.travellerCount ? ` + ${dist.travellerCount} 旅行者` : "";
    const sub = dist.supported
      ? `推荐 镇${dist.expected.townsfolk} / 外${dist.expected.outsider} / 爪${dist.expected.minion} / 魔${dist.expected.demon}`
      : `当前标准 ${dist.count} 人（支持 5–15 人）${travText}`;
    return `
      <div style="color:var(--gold);">${uiIcon("grimoire", 26)}</div>
      <div class="circle-center-title">准备大厅 · ${dist.count} 人${travText}</div>
      <div class="circle-center-sub">${sub}</div>
    `;
  }
  if (view.phase === "setup") {
    return `
      <div style="color:var(--gold);">${uiIcon("idcard", 26)}</div>
      <div class="circle-center-title">发牌就绪</div>
      <div class="circle-center-sub">确认全员已看牌后入夜</div>
    `;
  }
  if (view.phase === "night") {
    const queue = view.night_queue || [];
    const done = queue.filter((q) => q.done).length;
    const step = queue[view.night_cursor];
    return `
      <div style="color:#a5b4fc;">${uiIcon("moon", 26)}</div>
      <div class="circle-center-title">第 ${view.night_num} 夜</div>
      <div class="circle-center-sub">进度 ${done} / ${queue.length}${step ? `<br/>当前：${escapeHtml(step.label)}` : "<br/>队列已完成"}</div>
    `;
  }
  if (view.phase === "dawn") {
    const cnt = (view.pending_deaths || []).length;
    return `
      <div style="color:var(--warn);">${uiIcon("sun", 26)}</div>
      <div class="circle-center-title">黎明确认</div>
      <div class="circle-center-sub">待死亡 ${cnt} 人<br/>确认后公开</div>
    `;
  }
  if (view.phase === "day") {
    return `
      <div style="color:var(--gold);">${uiIcon("sun", 26)}</div>
      <div class="circle-center-title">第 ${view.day_num} 天</div>
      <div class="circle-center-sub">存活 ${aliveCount} / 票线 ${threshold}${view.on_the_block_seat ? `<br/><strong style="color:#fca5a5;">处决台：${view.on_the_block_seat}号(${view.on_the_block_votes}票)</strong>` : ""}</div>
    `;
  }
  return `
    <div style="color:var(--gold);">${uiIcon("crown", 28)}</div>
    <div class="circle-center-title">${view.winner === "good" ? "善良获胜" : "邪恶获胜"}</div>
    <div class="circle-center-sub">${escapeHtml(view.win_reason || "")}</div>
  `;
}

function renderBoard(view) {
  const ringEl = document.getElementById("st-ring-view");
  const listEl = document.getElementById("st-list-view");
  const wakingSeat = currentWakingSeat(view);

  ringEl.classList.toggle("hidden", viewMode !== "circle");
  listEl.classList.toggle("hidden", viewMode !== "list");

  if (viewMode === "circle") {
    renderTownSquareRing({
      container: ringEl,
      seats: view.seats,
      centerHtml: renderRingCenter(view),
      rotationDeg,
      renderToken: (s) => {
        const teamCls = s.team ? `team-${s.team}` : "team-public";
        const deadCls = s.alive ? "" : "is-dead";
        const wakingCls = wakingSeat === s.seat_num ? "is-waking" : "";
        const blockCls = view.on_the_block_seat === s.seat_num ? "is-on-block" : "";
        const shroud = s.alive ? "" : `<div class="token-shroud">${uiIcon("shroud", 20)}</div>`;
        const ghost = s.alive
          ? ""
          : `<div class="token-ghost ${s.ghost_vote_used ? "used" : ""}">${uiIcon("ghost", 10)}</div>`;
        const dotCls = !s.bound ? "unbound" : s.online ? "" : "offline";
        const rems = (s.reminders || [])
          .slice(0, 3)
          .map((r) => {
            const c = r.label === "中毒" || r.label === "死亡" ? "evil" : r.label === "被保护" ? "good" : "";
            return `<span class="reminder-pill ${c}">${escapeHtml(r.label)}</span>`;
          })
          .join("");
        const moreRem = (s.reminders || []).length > 3 ? `<span class="reminder-pill">+${s.reminders.length - 3}</span>` : "";

        const alignBadge =
          s.alignment === "evil"
            ? `<span class="token-sub-tag" style="color:#fca5a5;">恶</span>`
            : s.alignment === "good"
            ? `<span class="token-sub-tag" style="color:#86efac;">善</span>`
            : "";
        return `
          <button type="button" class="token-wrap" data-seat-click="${s.seat_num}">
            ${shroud}
            <div class="token-disc ${teamCls} ${deadCls} ${wakingCls} ${blockCls}">
              ${s.role_id ? roleIcon(s.role_id, s.team, 22) : `<span class="token-seat-num" style="font-size:16px;">?</span>`}
              <span class="token-role-name">${escapeHtml(s.role_name || "未分配")}</span>
              ${["drunk", "lunatic", "marionette"].includes(s.role_id) && s.apparent_role_name ? `<span class="token-sub-tag">伪:${escapeHtml(s.apparent_role_name)}</span>` : s.is_traveller ? `<span class="token-sub-tag" style="color:#e9d5ff;">旅行者</span>` : alignBadge}
              ${ghost}
              <span class="token-online-dot ${dotCls}"></span>
            </div>
            <div class="token-seat-plate"><span class="num">${s.seat_num}</span>${escapeHtml(s.name)}</div>
            ${rems || moreRem ? `<div class="reminder-stack">${rems}${moreRem}</div>` : ""}
          </button>
        `;
      },
    });
    ringEl.querySelectorAll("[data-seat-click]").forEach((btn) => {
      btn.addEventListener("click", () => openSeatSheet(Number(btn.dataset.seatClick)));
    });
  } else {
    listEl.innerHTML = `<div class="seat-list">
      ${view.seats
        .map((s) => {
          const isWake = wakingSeat === s.seat_num;
          const rems = (s.reminders || [])
            .map((r) => `<span class="reminder-pill">${escapeHtml(r.label)}</span>`)
            .join("");
          return `
            <div class="seat-list-row ${s.alive ? "" : "is-dead"} ${isWake ? "is-waking" : ""}" data-seat-click="${s.seat_num}">
              <div class="seat-mini-disc ${s.team ? `team-${s.team}` : ""}">
                ${s.role_id ? roleIcon(s.role_id, s.team, 20) : `<span class="mono" style="font-size:13px;">${s.seat_num}</span>`}
              </div>
              <div class="seat-list-info">
                <div class="seat-list-name">
                  <span style="color:var(--gold);">#${s.seat_num}</span>
                  <span>${escapeHtml(s.name)}</span>
                  <span class="badge ${s.bound ? (s.online ? "ok" : "") : "warn"}" style="font-size:10px; padding:1px 6px;">${s.bound ? (s.online ? "在线" : "离线") : "空座"}</span>
                </div>
                <div class="seat-list-meta">
                  <span class="badge ${teamBadgeClass(s.team)}" style="font-size:11px; padding:1px 6px;">${escapeHtml(s.role_name || "未分配")}</span>
                  ${s.is_traveller ? `<span class="badge traveller" style="font-size:10px;">旅行者</span>` : ""}
                  ${s.alignment ? `<span class="badge ${s.alignment === "evil" ? "evil" : "ok"}" style="font-size:10px;">${s.alignment === "evil" ? "恶" : "善"}</span>` : ""}
                  ${["drunk", "lunatic", "marionette"].includes(s.role_id) && s.apparent_role_name ? `<span class="badge warn" style="font-size:10px;">以为:${escapeHtml(s.apparent_role_name)}</span>` : ""}
                  ${!s.alive ? `<span class="badge dead" style="font-size:10px;">死亡·${s.ghost_vote_used ? "无票" : "有票"}</span>` : ""}
                  ${rems}
                </div>
              </div>
              <span class="muted">${uiIcon("chevron", 16)}</span>
            </div>
          `;
        })
        .join("")}
    </div>`;
    listEl.querySelectorAll("[data-seat-click]").forEach((row) => {
      row.addEventListener("click", () => openSeatSheet(Number(row.dataset.seatClick)));
    });
  }
}

function travellerAddHtml(view) {
  const list = (view.catalog_specials && view.catalog_specials.travellers) || [];
  if (!list.length) return "";
  const atCap = view.seats.length >= 20;
  return `
    <details class="clean-details" style="margin-top:8px;">
      <summary><span>添加旅行者（${atCap ? "已达 20 人上限" : "支持 16–20 人 / 中途入场"}）</span><span>${uiIcon("chevron", 14)}</span></summary>
      <div class="stack" style="gap:6px; padding-bottom:10px;">
        ${atCap ? `<div class="badge warn" style="white-space:normal;">总人数已达 20 人上限，无法继续添加旅行者。</div>` : ""}
        <input id="st-trav-name" type="text" maxlength="24" placeholder="旅行者昵称（如：阿旅）" style="padding:7px 10px; font-size:13px;" ${atCap ? "disabled" : ""} />
        <div class="row-nowrap">
          <select id="st-trav-role" style="flex:1.4; padding:7px 8px; font-size:13px;" ${atCap ? "disabled" : ""}>
            ${list.map((t) => `<option value="${t.id}">${escapeHtml(t.name)}</option>`).join("")}
          </select>
          <select id="st-trav-align" style="flex:0.8; padding:7px 8px; font-size:13px;" ${atCap ? "disabled" : ""}>
            <option value="good">善良</option>
            <option value="evil">邪恶</option>
          </select>
        </div>
        <button type="button" id="st-trav-add-btn" class="secondary sm" ${atCap ? "disabled" : ""}>${atCap ? "已达上限（20 人）" : "添加旅行者"}</button>
      </div>
    </details>
  `;
}

function bindTravellerAdd(dock) {
  const btn = dock.querySelector("#st-trav-add-btn");
  if (!btn) return;
  btn.addEventListener("click", () => {
    const name = (dock.querySelector("#st-trav-name")?.value || "").trim();
    const role_id = dock.querySelector("#st-trav-role")?.value;
    const alignment = dock.querySelector("#st-trav-align")?.value || "good";
    if (!role_id) return;
    act("add_traveller", { name, role_id, alignment });
  });
}

// Phase-contextual Control Dock
function renderDock(view) {
  const dock = document.getElementById("st-dock");
  const navDot = document.getElementById("nav-dock-dot");

  if (view.phase === "lobby" || view.phase === "setup") {
    navDot.classList.add("hidden");
    const dist = computeExpectedCounts(view.seats, view.script);
    const stdCount = dist.count;
    const travCount = dist.travellerCount || 0;
    const allAssigned = stdCount >= 5 && view.seats.every((s) => !!s.role_id);
    const teams = [
      ["townsfolk", "镇民"],
      ["outsider", "外来者"],
      ["minion", "爪牙"],
      ["demon", "恶魔"],
    ];
    dock.innerHTML = `
      <div class="space-between" style="margin-bottom:10px;">
        <h3 style="margin:0; font-size:16px; display:flex; align-items:center; gap:6px;">
          ${uiIcon("grimoire", 18)} ${view.phase === "lobby" ? "准备与配牌" : "发牌就绪"}
        </h3>
        <span class="badge gold">${stdCount} / 15 人${travCount ? ` (+${travCount}旅)` : ""}</span>
      </div>
      <div class="dist-grid" style="margin-bottom:10px;">
        ${teams
          .map(([t, label]) => {
            const actCnt = dist.actual[t];
            const expCnt = dist.expected ? dist.expected[t] : "-";
            const cls = dist.expected ? (actCnt === expCnt ? "ok" : "mismatch") : "";
            return `<div class="dist-box ${cls}"><div class="val">${actCnt}${dist.expected ? `/${expCnt}` : ""}</div><div class="lbl">${label}</div></div>`;
          })
          .join("")}
      </div>
      ${dist.modifiers.length ? `<div class="badge warn" style="margin-bottom:10px; white-space:normal;">${escapeHtml(dist.modifiers.join("；"))}</div>` : ""}
      <div class="stack">
        <div class="row">
          <button type="button" id="d-auto-setup" class="gold" style="flex:1;">${uiIcon("shuffle", 16)}随机配牌</button>
          <button type="button" id="d-add-seat" class="secondary" style="flex:1;">${uiIcon("plus", 16)}新增空座</button>
        </div>
        <button type="button" id="d-open-qr" class="secondary" style="width:100%;">${uiIcon("qr", 16)}展示玩家入座二维码</button>
        ${
          view.phase === "lobby"
            ? `<button type="button" id="d-deal" class="ok lg" style="width:100%;" ${allAssigned ? "" : "disabled"}>${uiIcon("idcard", 18)}确认发牌（玩家查看身份）</button>`
            : `<div class="row">
                <button type="button" id="d-deal" class="secondary" style="flex:1;">重新确认发牌</button>
                <button type="button" id="d-start-night" class="primary lg" style="flex:2;">${uiIcon("moon", 18)}进入第 1 夜</button>
              </div>`
        }
        <button type="button" id="d-open-bluffs" class="ghost sm" style="width:100%;">${uiIcon("settings", 14)}调整不在场身份 / 干扰项 / 传奇奇遇</button>
        ${travellerAddHtml(view)}
      </div>
    `;
    bindTravellerAdd(dock);
    document.getElementById("d-auto-setup").addEventListener("click", () => act("auto_setup", {}));
    document.getElementById("d-add-seat").addEventListener("click", () => act("add_seat", {}));
    document.getElementById("d-open-qr").addEventListener("click", () => {
      qrModal.classList.remove("hidden");
      updateShareUrls();
    });
    document.getElementById("d-open-bluffs").addEventListener("click", () => {
      settingsSheet.classList.remove("hidden");
      renderSettingsSheet(latestView);
    });
    const dealBtn = document.getElementById("d-deal");
    if (dealBtn) dealBtn.addEventListener("click", () => act("deal", {}));
    const nightBtn = document.getElementById("d-start-night");
    if (nightBtn) nightBtn.addEventListener("click", () => act("start_night", {}));
    return;
  }

  if (view.phase === "night") {
    const queue = view.night_queue || [];
    const step = queue[view.night_cursor];
    const stState = view.night_step_state || {};
    navDot.classList.toggle("hidden", !step || step.done);

    const chips = queue
      .map((item, idx) => {
        const isCur = idx === view.night_cursor && !item.done;
        const cls = item.done ? "done" : isCur ? "current" : "";
        return `<span class="step-chip ${cls}">${item.done ? uiIcon("check", 12) : isCur ? "▶" : ""}${escapeHtml(item.label)}</span>`;
      })
      .join("");

    if (!step || step.done) {
      dock.innerHTML = `
        <h3 style="margin:0 0 8px; display:flex; align-items:center; gap:6px;">${uiIcon("moon", 18)} 第 ${view.night_num} 夜 · 已完成</h3>
        <div class="stepper">${chips || '<span class="muted">本夜无唤醒角色</span>'}</div>
        <button type="button" id="n-go-dawn" class="gold lg" style="width:100%;">${uiIcon("sun", 18)}结束夜晚 · 进入黎明确认</button>
      `;
      document.getElementById("n-go-dawn").addEventListener("click", () => act("start_dawn", {}));
      return;
    }

    const highlightsHtml = (step.highlights || [])
      .map((h) => `<div class="badge evil" style="white-space:normal;">${uiIcon("warn", 12)} ${escapeHtml(h.text)}</div>`)
      .join("");

    if (step.kind === "minion_info" || step.kind === "demon_info") {
      dock.innerHTML = `
        <div class="space-between" style="margin-bottom:8px;">
          <h3 style="margin:0; font-size:16px;">第 ${view.night_num} 夜引导</h3>
          <button type="button" id="n-go-dawn" class="secondary sm">进入黎明</button>
        </div>
        <div class="stepper">${chips}</div>
        <div class="card-sub stack">
          <div style="font-size:17px; font-weight:800; color:#f6df8f;">${escapeHtml(step.label)}</div>
          <div class="muted">${escapeHtml(step.reminder)}</div>
          <button type="button" id="n-send-team" class="gold lg" style="width:100%;">${uiIcon("send", 16)}一键发送${escapeHtml(step.label)}</button>
          <button type="button" id="n-skip" class="ghost sm">跳过此步</button>
        </div>
      `;
      document.getElementById("n-go-dawn").addEventListener("click", () => act("start_dawn", {}));
      document.getElementById("n-send-team").addEventListener("click", () => act("send_info", { step_id: step.step_id }));
      document.getElementById("n-skip").addEventListener("click", () => act("skip_step", { step_id: step.step_id }));
      return;
    }

    const actorSeat = view.seats.find((s) => s.seat_num === step.seat_num);
    const submitted = actorSeat && actorSeat.current_choose && actorSeat.current_choose.submitted;
    const neededCount = Math.max(1, Number(step.choice_count || (step.role_id === "fortune_teller" ? 2 : 1)));

    if (nightDraftStepId !== step.step_id) {
      nightDraftStepId = step.step_id;
      nightManualChoices = [];
      nightBounceTarget = "";
    }

    const choices = submitted
      ? actorSeat.current_choose.choices
      : (stState.choices && stState.choices.length ? stState.choices : nightManualChoices);
    const sug = stState.suggestion;

    // Preserve ST edits unless step or suggestion changed
    const nextDraftKey = `${step.step_id}:${sug ? JSON.stringify(sug.text) + JSON.stringify(sug.false_text) : ""}`;
    if (nightDraftKey !== nextDraftKey) {
      nightDraftKey = nextDraftKey;
      if (sug) {
        if (!sug.reliable && sug.false_text) {
          nightDraftMode = "false";
          nightDraftText = sug.false_text;
          nightIncludeGrimoire = false;
        } else {
          nightDraftMode = "true";
          nightDraftText = sug.text || "";
          nightIncludeGrimoire = Boolean(sug.grimoire_snapshot && sug.reliable);
        }
      } else {
        nightDraftMode = "default";
        nightDraftText = "";
        nightIncludeGrimoire = null;
      }
    }

    const manualPickHtml =
      step.has_choice && !submitted
        ? `<div class="stack" style="gap:4px; padding-left:30px;">
            <div class="muted" style="font-size:11px;">若玩家未手机选人，可在此手动代选（需 ${neededCount} 人）：</div>
            <div class="choice-grid" style="margin:2px 0;">
              ${view.seats
                .map(
                  (s) => `
                <button type="button" class="choice-btn ${nightManualChoices.includes(s.seat_num) ? "selected" : ""}" data-n-manual="${s.seat_num}" style="padding:7px 4px; font-size:12px;">
                  <strong>#${s.seat_num}</strong>
                  <span>${escapeHtml(s.name)}</span>
                </button>`
                )
                .join("")}
            </div>
          </div>`
        : "";

    const primaryImpTarget = step.role_id === "imp" && choices.length ? view.seats.find((s) => s.seat_num === choices[0]) : null;
    const isMayorTarget =
      primaryImpTarget &&
      primaryImpTarget.role_id === "mayor" &&
      primaryImpTarget.alive &&
      !(primaryImpTarget.reminders || []).some((r) => r.label === "中毒" || r.label === "醉酒");
    const bounceHtml = isMayorTarget
      ? `<div class="field" style="margin:2px 0 0 30px;">
          <label for="n-bounce-select" style="color:var(--warn);">镇长替死转移目标（可选，默认不转移）</label>
          <select id="n-bounce-select" style="padding:7px 8px; font-size:13px;">
            <option value="">不转移（仍杀镇长 ${primaryImpTarget.seat_num}号）</option>
            ${view.seats
              .filter((s) => s.seat_num !== primaryImpTarget.seat_num)
              .map(
                (s) => `<option value="${s.seat_num}" ${String(nightBounceTarget) === String(s.seat_num) ? "selected" : ""}>转移给 ${s.seat_num}号 ${escapeHtml(s.name)}${s.alive ? "" : "(死)"}</option>`
              )
              .join("")}
          </select>
        </div>`
      : "";

    const grimToggleHtml =
      sug && sug.grimoire_snapshot
        ? `<label class="row" style="cursor:pointer; font-size:12px; gap:6px;">
            <input id="n-include-grim" type="checkbox" style="width:16px; height:16px;" ${nightIncludeGrimoire ? "checked" : ""} />
            <span>附带真实魔典快照（受干扰/发假信息请取消勾选）</span>
          </label>`
        : "";

    dock.innerHTML = `
      <div class="space-between" style="margin-bottom:8px;">
        <h3 style="margin:0; font-size:16px;">第 ${view.night_num} 夜引导</h3>
        <button type="button" id="n-go-dawn" class="secondary sm">进入黎明</button>
      </div>
      <div class="stepper">${chips}</div>
      <div class="card-sub stack">
        <div class="space-between">
          <div style="font-size:16px; font-weight:800; color:#f6df8f;">${escapeHtml(step.label)}</div>
          <button type="button" id="n-inspect-seat" class="secondary sm">查看座位</button>
        </div>
        ${highlightsHtml}
        <div class="muted">${escapeHtml(step.reminder)}</div>

        <div class="divider" style="margin:4px 0;"></div>

        <div class="row-nowrap">
          <span class="night-step-num">1</span>
          <button type="button" id="n-push-choose" class="secondary" style="flex:1;">${step.has_choice ? "推送选人卡给玩家" : "推送空选人卡（可选）"}</button>
          <span class="badge ${submitted ? "ok" : stState.pushed ? "warn" : ""}">${submitted ? "已提交" : stState.pushed ? "等待中" : "未推送"}</span>
        </div>

        <div class="row-nowrap">
          <span class="night-step-num">2</span>
          <button type="button" id="n-confirm-choice" class="warn" style="flex:1;">确认目标并生成建议</button>
        </div>
        <div class="muted" style="padding-left:30px; font-size:12px;">
          目标回显：${choices.length ? choices.map((c) => `<span class="badge gold">${c}号</span>`).join(" ") : step.has_choice ? "等待玩家选人（或手动代选）" : "无需选人（直接点第2步）"}
        </div>
        ${manualPickHtml}
        ${bounceHtml}

        <div class="row-nowrap" style="align-items:center;">
          <span class="night-step-num">3</span>
          <span style="font-size:13px; font-weight:700;">发送夜晚信息</span>
        </div>

        ${
          sug
            ? `<div class="stack" style="gap:6px;">
                <div class="row" style="gap:4px;">
                  <span class="badge ${sug.reliable ? "ok" : "evil"}">${sug.reliable ? "信息可靠" : "受醉酒/中毒影响 · 默认错误"}</span>
                  ${(sug.notes || []).map((n) => `<span class="badge warn" style="white-space:normal;">${escapeHtml(n)}</span>`).join("")}
                </div>
                <div class="row-nowrap" style="gap:6px;">
                  <div class="segmented" style="flex:1;">
                    <button type="button" class="seg-btn ${nightDraftMode === "true" ? "active" : ""}" data-sug-mode="true">真实建议</button>
                    ${sug.false_text ? `<button type="button" class="seg-btn ${nightDraftMode === "false" ? "active" : ""}" data-sug-mode="false">错误建议</button>` : ""}
                    ${sug.alt_text ? `<button type="button" class="seg-btn ${nightDraftMode === "alt" ? "active" : ""}" data-sug-mode="alt">${escapeHtml(sug.alt_label || "误登记")}</button>` : ""}
                  </div>
                  <button type="button" id="n-reroll" class="secondary sm" title="换一组建议">${uiIcon("shuffle", 14)}换一组</button>
                </div>
                ${grimToggleHtml}
              </div>`
            : ""
        }

        <textarea id="n-info-text" rows="2" placeholder="可选：编辑要发给玩家的夜晚信息...">${escapeHtml(nightDraftText)}</textarea>
        <div class="row">
          <button type="button" id="n-send-info" class="primary" style="flex:2;">${uiIcon("send", 15)}发送夜晚信息</button>
          <button type="button" id="n-skip" class="secondary" style="flex:1;">跳过</button>
        </div>
      </div>
    `;

    document.getElementById("n-go-dawn").addEventListener("click", () => act("start_dawn", {}));
    document.getElementById("n-inspect-seat").addEventListener("click", () => openSeatSheet(step.seat_num));
    document.getElementById("n-push-choose").addEventListener("click", () => act("push_choose", { step_id: step.step_id }));
    dock.querySelectorAll("[data-n-manual]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sn = Number(btn.dataset.nManual);
        if (nightManualChoices.includes(sn)) {
          nightManualChoices = nightManualChoices.filter((x) => x !== sn);
        } else if (neededCount === 1) {
          nightManualChoices = [sn];
        } else if (nightManualChoices.length < neededCount) {
          nightManualChoices.push(sn);
        }
        renderDock(latestView);
      });
    });
    const bounceSel = document.getElementById("n-bounce-select");
    if (bounceSel) {
      bounceSel.addEventListener("change", () => {
        nightBounceTarget = bounceSel.value;
      });
    }
    const grimChk = document.getElementById("n-include-grim");
    if (grimChk) {
      grimChk.addEventListener("change", () => {
        nightIncludeGrimoire = grimChk.checked;
      });
    }
    document.getElementById("n-confirm-choice").addEventListener("click", () => {
      const payload = { step_id: step.step_id };
      if (!submitted && nightManualChoices.length > 0) {
        payload.choices = [...nightManualChoices];
      }
      if (step.role_id === "po" && !submitted && nightManualChoices.length === 0) {
        payload.allow_empty = true;
      }
      if (isMayorTarget && nightBounceTarget) {
        payload.bounce_target = Number(nightBounceTarget);
      }
      act("confirm_choice", payload);
    });
    document.getElementById("n-skip").addEventListener("click", () => act("skip_step", { step_id: step.step_id }));

    const ta = document.getElementById("n-info-text");
    ta.addEventListener("input", () => {
      nightDraftText = ta.value;
    });
    dock.querySelectorAll("[data-sug-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        nightDraftMode = btn.dataset.sugMode;
        if (nightDraftMode === "true") {
          nightDraftText = sug.text || "";
          nightIncludeGrimoire = Boolean(sug.grimoire_snapshot && sug.reliable);
        } else if (nightDraftMode === "false") {
          nightDraftText = sug.false_text || "";
          nightIncludeGrimoire = false;
        } else if (nightDraftMode === "alt") {
          nightDraftText = sug.alt_text || "";
          nightIncludeGrimoire = false;
        }
        renderDock(latestView);
      });
    });
    const rerollBtn = document.getElementById("n-reroll");
    if (rerollBtn) {
      rerollBtn.addEventListener("click", () => {
        nightDraftKey = "";
        act("reroll_suggestion", { step_id: step.step_id });
      });
    }
    document.getElementById("n-send-info").addEventListener("click", () => {
      const payload = { step_id: step.step_id, text: ta.value.trim() };
      if (sug && sug.grimoire_snapshot) {
        payload.include_grimoire = Boolean(nightIncludeGrimoire);
      }
      act("send_info", payload);
    });
    return;
  }

  if (view.phase === "dawn") {
    navDot.classList.remove("hidden");
    const pendingList = view.pending_deaths || [];
    const pendingSet = new Set(pendingList);
    const statusBar = pendingList.length
      ? `<div class="alert-bar crimson" style="margin-bottom:8px;"><span>${uiIcon("skull", 14)} <strong>当前已预选今晚死亡：</strong>${pendingList.map((n) => `${n}号`).join("、")}（点击座位可取消或增选，直接点下方按钮即可公开）</span></div>`
      : `<div class="alert-bar gold" style="margin-bottom:8px;"><span>${uiIcon("sun", 14)} <strong>当前为平安夜（无人死亡）</strong>，如需增选请点击座位。</span></div>`;
    dock.innerHTML = `
      <h3 style="margin:0 0 8px; display:flex; align-items:center; gap:6px;">${uiIcon("sun", 18)} 黎明死亡确认</h3>
      ${statusBar}
      <div class="muted" style="margin-bottom:8px;">公开前不会同步给玩家与大屏。</div>
      ${(view.pending_dawn_notes || []).map((n) => `<div class="badge warn" style="margin-bottom:4px; white-space:normal;">${escapeHtml(n)}</div>`).join("")}
      <div class="choice-grid">
        ${view.seats
          .map(
            (s) => `
          <button type="button" class="choice-btn ${pendingSet.has(s.seat_num) ? "danger-selected" : ""}" data-dawn-seat="${s.seat_num}">
            <strong style="color:var(--gold);">#${s.seat_num}</strong>
            <span>${escapeHtml(s.name)}</span>
            ${pendingSet.has(s.seat_num) ? `<span class="badge evil" style="font-size:10px; padding:1px 5px;">✓ 待死亡</span>` : !s.alive ? `<span class="muted" style="font-size:10px;">已死</span>` : ""}
          </button>`
          )
          .join("")}
      </div>
      <button type="button" id="btn-announce-dawn" class="gold lg" style="width:100%;">${uiIcon("sun", 18)}天亮并公开死亡名单</button>
    `;
    dock.querySelectorAll("[data-dawn-seat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sn = Number(btn.dataset.dawnSeat);
        const next = new Set(latestView.pending_deaths || []);
        if (next.has(sn)) next.delete(sn);
        else next.add(sn);
        act("set_pending_deaths", { seats: [...next] });
      });
    });
    document.getElementById("btn-announce-dawn").addEventListener("click", () => act("announce_dawn", {}));
    return;
  }

  if (view.phase === "day") {
    navDot.classList.add("hidden");
    const seatOpts = view.seats
      .map((s) => `<option value="${s.seat_num}">${s.seat_num}号 ${escapeHtml(s.name)}${s.alive ? "" : "(死)"}</option>`)
      .join("");
    const nom = view.active_nomination;

    let subHtml = "";
    if (daySubTab === "nom") {
      let voteBox = "";
      if (nom && !nom.closed) {
        if (view.settings.vote_mode === "offline") {
          const order = (nom.vote_order && nom.vote_order.length) ? nom.vote_order : view.seats.map((s) => s.seat_num);
          const bm = view.butler_master;
          let butlerTipHtml = "";
          if (bm) {
            const masterYes = offlineVoteYes.has(bm.master_seat);
            const butlerYes = offlineVoteYes.has(bm.butler_seat);
            const conflict = butlerYes && !masterYes;
            butlerTipHtml = `<div class="badge ${conflict ? "evil" : "gold"}" style="white-space:normal;">
              管家 #${bm.butler_seat} 的主人是 #${bm.master_seat}（主人当前：${masterYes ? "已举手" : "未举手"}${conflict ? " · 注意：管家违规举手！" : ""}）
            </div>`;
          }
          voteBox = `
            <div class="card-sub stack" style="margin-top:8px;">
              <div class="space-between">
                <strong>线下记票：${nom.nominator}号 提名 ${nom.nominee}号</strong>
                <span class="badge gold">需 ${nom.threshold} 票</span>
              </div>
              <div class="muted" style="font-size:11px;">按顺时针唱票序（被提名者最后）点击举手玩家：</div>
              ${butlerTipHtml}
              <div class="choice-grid" style="margin:2px 0;">
                ${order
                  .map((sn) => {
                    const s = view.seats.find((x) => x.seat_num === sn);
                    if (!s) return "";
                    const dis = !s.alive && s.ghost_vote_used;
                    return `<button type="button" class="choice-btn ${offlineVoteYes.has(s.seat_num) ? "selected" : ""}" data-off-vote="${s.seat_num}" ${dis ? "disabled" : ""}>
                      <strong>#${s.seat_num}</strong>
                      <span>${escapeHtml(s.name)}</span>
                      <span class="muted" style="font-size:10px;">${s.alive ? "存活" : dis ? "无票" : "幽灵票"}</span>
                    </button>`;
                  })
                  .join("")}
              </div>
              <button type="button" id="d-record-vote" class="gold" style="width:100%;">确认本轮票数（${offlineVoteYes.size} 票）</button>
            </div>
          `;
        } else {
          const pct = Math.min(100, Math.round((nom.yes_seats.length / Math.max(1, nom.threshold)) * 100));
          const order = (nom.vote_order && nom.vote_order.length) ? nom.vote_order : view.seats.map((s) => s.seat_num);
          const yesSet = new Set(nom.yes_seats || []);
          const bm = view.butler_master;
          let butlerTipHtml = "";
          if (bm) {
            const masterYes = yesSet.has(bm.master_seat);
            const butlerYes = yesSet.has(bm.butler_seat);
            const conflict = butlerYes && !masterYes;
            butlerTipHtml = `<div class="badge ${conflict ? "evil" : "gold"}" style="white-space:normal;">
              管家 #${bm.butler_seat} 的主人是 #${bm.master_seat}（主人当前：${masterYes ? "已赞成" : "未赞成"}${conflict ? " · 注意：管家违规赞成！" : ""}）
            </div>`;
          }
          voteBox = `
            <div class="card-sub stack" style="margin-top:8px;">
              <div class="space-between">
                <strong>手机投票：${nom.nominator}→${nom.nominee}</strong>
                <span class="badge gold">${nom.yes_seats.length} / ${nom.threshold} 票</span>
              </div>
              <div class="progress-bar"><div class="progress-fill" style="width:${pct}%;"></div></div>
              <div class="muted">已表决 ${nom.voted_seats.length} 人 · 赞成：${order.filter((n) => yesSet.has(n)).map((n) => `${n}号`).join("、") || "暂无"}</div>
              ${butlerTipHtml}
              <div class="muted" style="font-size:11px;">说书人混合代投（按顺时针唱票序，点击切换赞成/不投）：</div>
              <div class="choice-grid" style="margin:2px 0;">
                ${order
                  .map((sn) => {
                    const s = view.seats.find((x) => x.seat_num === sn);
                    if (!s) return "";
                    const dis = !s.alive && s.ghost_vote_used;
                    const isYes = yesSet.has(sn);
                    return `<button type="button" class="choice-btn ${isYes ? "selected" : ""}" data-proxy-vote="${sn}" data-next-vote="${isYes ? "0" : "1"}" ${dis && !isYes ? "disabled" : ""} style="padding:7px 4px; font-size:12px;">
                      <strong>#${sn}</strong>
                      <span>${escapeHtml(s.name)}</span>
                      <span class="muted" style="font-size:10px;">${isYes ? "赞成" : s.alive ? "未赞成" : dis ? "无票" : "幽灵票"}</span>
                    </button>`;
                  })
                  .join("")}
              </div>
              <div class="row">
                ${!nom.open ? `<button type="button" id="d-open-vote" class="gold" style="flex:1;">开启手机投票</button>` : ""}
                <button type="button" id="d-close-vote" class="warn" style="flex:1;">结束投票并计票</button>
              </div>
            </div>
          `;
        }
      }

      const virginExecBtn =
        nom && nom.virgin_triggered_seat && !view.executed_today_seat
          ? `<button type="button" id="d-virgin-exec" class="primary lg" style="width:100%;">按贞洁者规则立即处决 ${nom.virgin_triggered_seat}号</button>`
          : "";
      const witchKillBtn =
        nom && nom.witch_cursed_seat
          ? `<button type="button" id="d-witch-kill" class="primary lg" style="width:100%;">按女巫诅咒击杀 ${nom.witch_cursed_seat}号</button>`
          : "";

      const histList = view.day_nominations_history || [];
      const historyHtml = histList.length
        ? `<details class="clean-details">
            <summary><span>今日提名记录</span><span class="badge">${histList.length}</span></summary>
            <div class="nom-history-list" style="padding-bottom:10px;">
              ${histList
                .map(
                  (h) => `<div class="nom-history-row">
                    <span><strong>${h.nominator}号 → ${h.nominee}号</strong></span>
                    <span class="muted">${h.yes_count}/${h.threshold} 票（${h.passed ? "上台" : h.tied ? "平票" : "未过"}）</span>
                  </div>`
                )
                .join("")}
            </div>
          </details>`
        : "";

      const exile = view.active_exile;
      let exileBoxHtml = "";
      if (exile && !exile.closed) {
        const eYesSet = new Set(exile.yes_seats || []);
        exileBoxHtml = `
          <div class="card-sub stack" style="margin-bottom:8px; border-color:rgba(168,85,247,0.5);">
            <div class="space-between">
              <strong style="color:#e9d5ff;">流放投票：旅行者 #${exile.target_seat} ${escapeHtml(exile.target_name || "")}</strong>
              <span class="badge traveller">${eYesSet.size} / ${exile.threshold}</span>
            </div>
            <div class="muted" style="font-size:11px;">死活皆可投 · 不消耗幽灵票 · 不占用今日处决</div>
            <div class="choice-grid" style="margin:2px 0;">
              ${view.seats
                .map((s) => {
                  const isYes = eYesSet.has(s.seat_num);
                  return `<button type="button" class="choice-btn ${isYes ? "selected" : ""}" data-exile-vote="${s.seat_num}" data-exile-next="${isYes ? "0" : "1"}" style="padding:7px 4px; font-size:12px;">
                    <strong>#${s.seat_num}</strong>
                    <span>${escapeHtml(s.name)}</span>
                    <span class="muted" style="font-size:10px;">${isYes ? "赞成流放" : s.alive ? "未赞成" : "死·可投"}</span>
                  </button>`;
                })
                .join("")}
            </div>
            <button type="button" id="d-close-exile" class="warn" style="width:100%;">结束流放并结算</button>
          </div>
        `;
      }

      subHtml = `
        ${exileBoxHtml}
        <div class="card-sub stack">
          <strong>发起提名</strong>
          <div class="row-nowrap">
            <select id="d-nominator" style="flex:1;">${seatOpts}</select>
            <span class="muted">提名</span>
            <select id="d-nominee" style="flex:1;">${seatOpts}</select>
          </div>
          <label class="row" style="cursor:pointer; font-size:12px; gap:6px; color:var(--muted);">
            <input id="d-nom-force" type="checkbox" style="width:16px; height:16px;" ${nomForce ? "checked" : ""} />
            <span>允许违规/重复提名（强制）</span>
          </label>
          <button type="button" id="d-nominate" class="warn" style="width:100%;">${uiIcon("hand", 16)}发起提名</button>
        </div>
        ${witchKillBtn}
        ${virginExecBtn}
        ${voteBox}
        ${historyHtml}
      `;
    } else if (daySubTab === "exec") {
      subHtml = `
        <div class="card-sub stack">
          <div class="space-between">
            <strong>处决台</strong>
            ${view.on_the_block_seat ? `<span class="badge evil">${view.on_the_block_seat}号（${view.on_the_block_votes}票）</span>` : `<span class="muted">暂无</span>`}
          </div>
          ${view.executed_today_seat ? `<div class="badge dead">今日已处决：${view.executed_today_seat}号</div>` : ""}
          <div class="row-nowrap">
            <select id="d-exec-seat" style="flex:1;">
              ${view.seats.map((s) => `<option value="${s.seat_num}" ${view.on_the_block_seat === s.seat_num ? "selected" : ""}>${s.seat_num}号 ${escapeHtml(s.name)}${s.alive ? "" : "(死)"}</option>`).join("")}
            </select>
            <button type="button" id="d-execute" class="primary">${uiIcon("sword", 15)}执行处决</button>
          </div>
        </div>
        ${
          scriptHasRole(view, "slayer")
            ? `<div class="card-sub stack">
                <strong>猎手公开开枪</strong>
                <div class="row-nowrap">
                  <select id="d-slayer-shooter" style="flex:1;">${seatOpts}</select>
                  <span class="muted">射向</span>
                  <select id="d-slayer-target" style="flex:1;">${seatOpts}</select>
                </div>
                <button type="button" id="d-slayer-btn" class="secondary" style="width:100%;">${uiIcon("target", 16)}记录猎手开枪</button>
              </div>`
            : ""
        }
        <div class="card-sub stack">
          <strong>非处决状态调整</strong>
          <div class="row-nowrap">
            <select id="d-kill-seat" style="flex:1;">${seatOpts}</select>
            <button type="button" id="d-kill-btn" class="secondary sm">击杀</button>
            <button type="button" id="d-revive-btn" class="secondary sm">复活</button>
          </div>
        </div>
      `;
    } else {
      subHtml = `
        <div class="card-sub stack">
          <div class="muted">确认本局获胜阵营后，将按房主设置的「终局公开」规则向全员展示结果。</div>
          <button type="button" id="d-win-good" class="ok lg" style="width:100%;">${uiIcon("crown", 16)}宣布善良阵营获胜</button>
          <button type="button" id="d-win-evil" class="primary lg" style="width:100%;">${uiIcon("skull", 16)}宣布邪恶阵营获胜</button>
        </div>
      `;
    }

    dock.innerHTML = `
      <div class="space-between" style="margin-bottom:8px;">
        <h3 style="margin:0; font-size:16px; display:flex; align-items:center; gap:6px;">${uiIcon("sun", 18)} 第 ${view.day_num} 天</h3>
        <button type="button" id="d-go-night" class="secondary sm">${uiIcon("moon", 14)}进入夜晚</button>
      </div>
      <div class="card-sub space-between" style="margin-bottom:10px; padding:8px 10px;">
        <span class="badge gold" style="font-size:12px;">${uiIcon("clock", 13)}<span id="d-timer-display">--</span></span>
        <div class="row" style="gap:4px;">
          <button type="button" class="secondary sm" data-timer="180" data-tlabel="私聊讨论">3分</button>
          <button type="button" class="secondary sm" data-timer="300" data-tlabel="公开讨论">5分</button>
          <button type="button" class="secondary sm" data-timer="480" data-tlabel="自由讨论">8分</button>
          <button type="button" class="ghost sm" data-timer="0" data-tlabel="">停止</button>
        </div>
      </div>
      <div class="segmented" style="margin-bottom:10px;">
        <button type="button" class="seg-btn ${daySubTab === "nom" ? "active" : ""}" data-dsub="nom">提名投票</button>
        <button type="button" class="seg-btn ${daySubTab === "exec" ? "active" : ""}" data-dsub="exec">处决与技能</button>
        <button type="button" class="seg-btn ${daySubTab === "end" ? "active" : ""}" data-dsub="end">结束对局</button>
      </div>
      <div class="stack">${subHtml}${travellerAddHtml(view)}</div>
    `;

    bindTravellerAdd(dock);
    dock.querySelectorAll("[data-exile-vote]").forEach((btn) => {
      btn.addEventListener("click", () => {
        act("cast_exile_vote", {
          seat_num: Number(btn.dataset.exileVote),
          vote: btn.dataset.exileNext === "1",
        });
      });
    });
    const closeExileBtn = document.getElementById("d-close-exile");
    if (closeExileBtn) closeExileBtn.addEventListener("click", () => act("close_exile", {}));
    document.getElementById("d-go-night").addEventListener("click", () => act("start_night", {}));
    updateStTimerDisplay();
    dock.querySelectorAll("[data-timer]").forEach((btn) => {
      btn.addEventListener("click", () => {
        act("set_timer", { seconds: Number(btn.dataset.timer), label: btn.dataset.tlabel });
      });
    });
    dock.querySelectorAll("[data-dsub]").forEach((btn) => {
      btn.addEventListener("click", () => {
        daySubTab = btn.dataset.dsub;
        renderDock(latestView);
      });
    });

    if (daySubTab === "nom") {
      const nomForceEl = document.getElementById("d-nom-force");
      if (nomForceEl) {
        nomForceEl.addEventListener("change", () => {
          nomForce = nomForceEl.checked;
        });
      }
      document.getElementById("d-nominate").addEventListener("click", () => {
        offlineVoteYes = new Set();
        act("nominate", {
          nominator: Number(document.getElementById("d-nominator").value),
          nominee: Number(document.getElementById("d-nominee").value),
          force: Boolean(nomForceEl && nomForceEl.checked),
        });
      });
      const witchKill = document.getElementById("d-witch-kill");
      if (witchKill && nom && nom.witch_cursed_seat) {
        witchKill.addEventListener("click", () => {
          act("kill_seat", { seat_num: Number(nom.witch_cursed_seat) });
        });
      }
      const virginExec = document.getElementById("d-virgin-exec");
      if (virginExec && nom && nom.virgin_triggered_seat) {
        virginExec.addEventListener("click", () => {
          act("execute", { seat_num: Number(nom.virgin_triggered_seat) });
        });
      }
      dock.querySelectorAll("[data-off-vote]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const sn = Number(btn.dataset.offVote);
          if (offlineVoteYes.has(sn)) offlineVoteYes.delete(sn);
          else offlineVoteYes.add(sn);
          renderDock(latestView);
        });
      });
      const recBtn = document.getElementById("d-record-vote");
      if (recBtn) {
        recBtn.addEventListener("click", () => {
          act("record_vote", { yes_seats: [...offlineVoteYes] });
          offlineVoteYes = new Set();
        });
      }
      dock.querySelectorAll("[data-proxy-vote]").forEach((btn) => {
        btn.addEventListener("click", () => {
          act("cast_vote", {
            seat_num: Number(btn.dataset.proxyVote),
            vote: btn.dataset.nextVote === "1",
          });
        });
      });
      const openBtn = document.getElementById("d-open-vote");
      if (openBtn) openBtn.addEventListener("click", () => act("open_vote", {}));
      const closeBtn = document.getElementById("d-close-vote");
      if (closeBtn) closeBtn.addEventListener("click", () => act("close_vote", {}));
    } else if (daySubTab === "exec") {
      document.getElementById("d-execute").addEventListener("click", () => {
        act("execute", { seat_num: Number(document.getElementById("d-exec-seat").value) });
      });
      const slayerBtn = document.getElementById("d-slayer-btn");
      if (slayerBtn) {
        slayerBtn.addEventListener("click", () => {
          act("slayer_shot", {
            shooter: Number(document.getElementById("d-slayer-shooter").value),
            target: Number(document.getElementById("d-slayer-target").value),
          });
        });
      }
      document.getElementById("d-kill-btn").addEventListener("click", () => {
        act("kill_seat", { seat_num: Number(document.getElementById("d-kill-seat").value) });
      });
      document.getElementById("d-revive-btn").addEventListener("click", () => {
        act("revive_seat", { seat_num: Number(document.getElementById("d-kill-seat").value) });
      });
    } else {
      document.getElementById("d-win-good").addEventListener("click", () => {
        act("end_game", { winner: "good", reason: "说书人宣布善良阵营获胜" });
      });
      document.getElementById("d-win-evil").addEventListener("click", () => {
        act("end_game", { winner: "evil", reason: "说书人宣布邪恶阵营获胜" });
      });
    }
    return;
  }

  // Ended phase
  navDot.classList.add("hidden");
  dock.innerHTML = `
    <div class="stack" style="text-align:center;">
      <div style="color:var(--gold); margin:0 auto;">${uiIcon("crown", 40)}</div>
      <h3 style="margin:0;">${view.winner === "good" ? "善良阵营获胜" : "邪恶阵营获胜"}</h3>
      <div class="muted">${escapeHtml(view.win_reason || "")}</div>
      <div class="row">
        <button type="button" id="end-exp-txt" class="secondary" style="flex:1;">${uiIcon("download", 15)}导出 TXT</button>
        <button type="button" id="end-exp-json" class="gold" style="flex:1;">${uiIcon("download", 15)}导出 JSON</button>
      </div>
      <button type="button" id="end-reset-game" class="primary lg" style="width:100%;">原班人马再来一局</button>
      <button type="button" id="end-dissolve-room" class="ghost" style="width:100%; color:#fca5a5; border:1px solid rgba(239,68,68,0.45);">${uiIcon("trash", 15)}解散并关闭房间</button>
    </div>
  `;
  document.getElementById("end-exp-txt").addEventListener("click", () => downloadLog("text"));
  document.getElementById("end-exp-json").addEventListener("click", () => downloadLog("json"));
  document.getElementById("end-reset-game").addEventListener("click", () => {
    if (window.confirm("确定重置本房间并保留当前所有座位与绑定，开始新一局吗？")) {
      act("reset_game", {});
    }
  });
  document.getElementById("end-dissolve-room").addEventListener("click", openDissolveModal);
}

// Seat Inspector Sheet
function renderSeatSheet(view) {
  if (inspectedSeatNum === null) return;
  const seat = view.seats.find((s) => s.seat_num === inspectedSeatNum);
  if (!seat) {
    closeSeatSheet();
    return;
  }
  const idx = view.seats.indexOf(seat);
  const roles = view.script.roles || [];
  const canEditSetup = view.phase === "lobby" || view.phase === "setup";
  const canEditRole = view.phase !== "ended";
  const isRH = view.red_herring_seat === seat.seat_num;

  document.getElementById("seat-sheet-title").innerHTML =
    `<span class="badge gold">#${seat.seat_num}</span> ${escapeHtml(seat.name)}`;

  const roleObj = roles.find((r) => r.id === seat.role_id);
  const currentAbilityHtml = roleObj?.ability
    ? `<div class="muted" style="font-size:12px; line-height:1.45; margin-top:4px; padding:6px 8px; background:rgba(255,255,255,0.03); border-radius:8px;">
        <div>${escapeHtml(roleObj.ability)}</div>
        <div style="margin-top:4px;"><a href="${escapeHtml(apiUrl(`/wiki?role=${encodeURIComponent(roleObj.id)}`))}" target="_blank" rel="noopener" style="color:var(--gold); font-size:11px; text-decoration:none;">查看 Wiki 裁决 ↗</a></div>
      </div>`
    : "";

  const roleGridHtml = ["townsfolk", "outsider", "minion", "demon"]
    .map((team) => {
      const list = roles.filter((r) => r.team === team);
      if (!list.length) return "";
      return `
        <div style="margin-top:8px;">
          <span class="badge ${teamBadgeClass(team)}">${teamLabel(team)}</span>
          <div class="role-grid">
            ${list
              .map(
                (r) => `
              <button type="button" class="role-pick-btn team-${team} ${seat.role_id === r.id ? "active" : ""}" data-pick-role="${r.id}" title="${escapeHtml(r.ability || "")}">
                ${roleIcon(r.id, team, 18)}
                <span>${escapeHtml(r.name)}</span>
              </button>`
              )
              .join("")}
          </div>
        </div>
      `;
    })
    .join("");

  const roleSection = canEditSetup
    ? `${currentAbilityHtml}${roleGridHtml}`
    : canEditRole
    ? `<div class="card-sub stack" style="margin-bottom:8px; gap:4px;">
         <div class="row">${roleIcon(seat.role_id, seat.team, 24)}<strong>${escapeHtml(seat.role_name || "未分配")}</strong><span class="badge ${teamBadgeClass(seat.team)}">${teamLabel(seat.team)}</span></div>
         ${currentAbilityHtml}
       </div>
       <details class="clean-details">
         <summary><span>局中修改角色</span><span>${uiIcon("chevron", 14)}</span></summary>
         <div style="padding-bottom:10px;">
           <div class="muted" style="font-size:11px; margin-bottom:4px;">修改将记录日志并立即刷新夜晚队列</div>
           ${roleGridHtml}
         </div>
       </details>`
    : `<div class="card-sub stack" style="gap:4px;"><div class="row">${roleIcon(seat.role_id, seat.team, 24)}<strong>${escapeHtml(seat.role_name || "未分配")}</strong><span class="badge ${teamBadgeClass(seat.team)}">${teamLabel(seat.team)}</span></div>${currentAbilityHtml}</div>`;

  const misledMeta = MISLED_ROLE_META[seat.role_id];
  const drunkSection =
    misledMeta && canEditRole
      ? `<div class="card-sub" style="margin-top:10px;">
          <div style="font-size:12px; font-weight:700; color:var(--gold); margin-bottom:4px;">${escapeHtml(misledMeta.label)}</div>
          <div class="role-grid">
            ${roles
              .filter((r) => misledMeta.teams.includes(r.team) && r.id !== "drunk")
              .map(
                (r) => `
              <button type="button" class="role-pick-btn team-${r.team} ${seat.apparent_role_id === r.id ? "active" : ""}" data-pick-fake="${r.id}" title="${escapeHtml(r.ability || "")}">
                ${roleIcon(r.id, r.team, 16)}
                <span>${escapeHtml(r.name)}</span>
              </button>`
              )
              .join("")}
          </div>
        </div>`
      : "";

  const privateCardSection = `
    <div class="card-sub stack" style="gap:8px;">
      <div style="font-size:12px; font-weight:700; color:var(--muted);">发送私密提示卡</div>
      <div class="preset-pills">
        ${PRIVATE_CARD_TEMPLATES.map(
          (tpl) => `<button type="button" class="secondary sm" data-priv-tpl="${escapeHtml(tpl.text)}">${escapeHtml(tpl.label)}</button>`
        ).join("")}
      </div>
      <div class="row-nowrap">
        <input id="ss-priv-text" type="text" placeholder="输入发给该玩家的提示..." style="flex:1; padding:7px 10px; font-size:13px;" />
        <button type="button" id="ss-priv-send" class="gold sm">${uiIcon("send", 13)}发送</button>
      </div>
    </div>
  `;

  document.getElementById("seat-sheet-body").innerHTML = `
    <div class="stack">
      <div class="row-nowrap">
        <input id="ss-name-input" type="text" maxlength="24" value="${escapeHtml(seat.name)}" style="flex:1;" />
        <button type="button" id="ss-rename-btn" class="secondary sm">改名</button>
      </div>

      <div class="row">
        <button type="button" id="ss-toggle-alive" class="${seat.alive ? "secondary" : "ok"} sm">
          ${seat.alive ? `${uiIcon("skull", 14)}标记死亡` : "恢复存活"}
        </button>
        ${!seat.alive ? `<button type="button" id="ss-toggle-ghost" class="secondary sm">${uiIcon("ghost", 14)}${seat.ghost_vote_used ? "恢复幽灵票" : "标记幽灵票已用"}</button>` : ""}
        ${
          scriptHasRole(view, "fortune_teller") || view.red_herring_seat != null
            ? `<button type="button" id="ss-toggle-rh" class="${isRH ? "gold" : "secondary"} sm">
                ${isRH ? "取消占卜师干扰项" : "设为占卜师干扰项"}
              </button>`
            : ""
        }
      </div>

      <div class="card-sub space-between" style="padding:8px 10px;">
        <span style="font-size:12px; font-weight:700; color:var(--muted);">独立阵营覆盖</span>
        <div class="segmented" style="padding:2px; width:180px;">
          <button type="button" class="seg-btn ${!seat.alignment ? "active" : ""}" data-set-align="" style="padding:4px 6px; font-size:11px;">自动</button>
          <button type="button" class="seg-btn ${seat.alignment === "good" ? "active" : ""}" data-set-align="good" style="padding:4px 6px; font-size:11px;">善良</button>
          <button type="button" class="seg-btn ${seat.alignment === "evil" ? "active" : ""}" data-set-align="evil" style="padding:4px 6px; font-size:11px;">邪恶</button>
        </div>
      </div>

      ${
        seat.is_traveller
          ? `<div class="card-sub row" style="padding:8px 10px;">
              ${view.phase === "day" && seat.alive ? `<button type="button" id="ss-start-exile" class="warn sm" style="flex:1;">发起流放投票</button>` : ""}
              ${view.phase !== "ended" ? `<button type="button" id="ss-remove-trav" class="primary sm" style="flex:1;">移除旅行者</button>` : ""}
            </div>`
          : ""
      }

      <div class="card-sub">
        <div style="font-size:12px; font-weight:700; color:var(--muted); margin-bottom:6px;">提示标记</div>
        <div class="row" style="margin-bottom:8px;">
          ${(seat.reminders || []).length
            ? seat.reminders
                .map(
                  (r) => `<button type="button" class="badge warn" style="cursor:pointer;" data-del-rem="${r.id}">${escapeHtml(r.label)} ×</button>`
                )
                .join("")
            : `<span class="muted" style="font-size:12px;">暂无标记</span>`}
        </div>
        <div class="preset-pills">
          ${buildPresetReminders(view)
            .map(
              (p) => `<button type="button" class="secondary sm" data-add-preset="${escapeHtml(p.label)}" data-role="${escapeHtml(p.role_id)}" data-sr="${p.single_round ? "1" : "0"}">+ ${escapeHtml(p.label)}</button>`
            )
            .join("")}
        </div>
        <div class="row-nowrap" style="margin-top:8px;">
          <input id="ss-rem-input" type="text" placeholder="自定义标记名..." style="flex:1; padding:7px 10px; font-size:13px;" />
          <label class="row-nowrap muted" style="font-size:11px; gap:4px; white-space:nowrap;">
            <input id="ss-rem-sr" type="checkbox" style="width:auto;" />单回合
          </label>
          <button type="button" id="ss-rem-add" class="gold sm">添加</button>
        </div>
      </div>

      ${privateCardSection}

      <div class="card-sub">
        <div class="space-between" style="margin-bottom:4px;">
          <strong style="font-size:13px;">角色分配</strong>
          ${canEditSetup && seat.role_id ? `<button type="button" id="ss-clear-role" class="ghost sm">清空</button>` : ""}
        </div>
        ${roleSection}
        ${drunkSection}
      </div>

      <div class="row">
        ${canEditSetup && idx > 0 ? `<button type="button" id="ss-move-prev" class="secondary sm">${uiIcon("arrowUp", 14)}逆时针移</button>` : ""}
        ${canEditSetup && idx < view.seats.length - 1 ? `<button type="button" id="ss-move-next" class="secondary sm">${uiIcon("arrowDown", 14)}顺时针移</button>` : ""}
        ${seat.bound ? `<button type="button" id="ss-unbind" class="warn sm">${uiIcon("unbind", 14)}解绑设备</button>` : ""}
        ${view.phase === "lobby" ? `<button type="button" id="ss-remove" class="primary sm">${uiIcon("trash", 14)}移除座位</button>` : ""}
      </div>
    </div>
  `;

  document.getElementById("ss-rename-btn").addEventListener("click", () => {
    const val = document.getElementById("ss-name-input").value.trim();
    if (val) act("rename", { seat_num: seat.seat_num, name: val });
  });
  document.getElementById("ss-toggle-alive").addEventListener("click", () => {
    act(seat.alive ? "kill_seat" : "revive_seat", { seat_num: seat.seat_num });
  });
  const ghostBtn = document.getElementById("ss-toggle-ghost");
  if (ghostBtn) {
    ghostBtn.addEventListener("click", () =>
      act("toggle_ghost_vote", { seat_num: seat.seat_num, used: !seat.ghost_vote_used })
    );
  }
  const rhBtn = document.getElementById("ss-toggle-rh");
  if (rhBtn) {
    rhBtn.addEventListener("click", () => {
      act("set_red_herring", { seat_num: isRH ? null : seat.seat_num });
    });
  }
  document.querySelectorAll("[data-set-align]").forEach((btn) => {
    btn.addEventListener("click", () => {
      act("set_alignment", { seat_num: seat.seat_num, alignment: btn.dataset.setAlign || null });
    });
  });
  const exileBtn = document.getElementById("ss-start-exile");
  if (exileBtn) {
    exileBtn.addEventListener("click", () => {
      act("start_exile", { seat_num: seat.seat_num });
      closeSeatSheet();
    });
  }
  const rmTravBtn = document.getElementById("ss-remove-trav");
  if (rmTravBtn) {
    rmTravBtn.addEventListener("click", () => {
      if (window.confirm(`确定移除旅行者 #${seat.seat_num} ${seat.name} 吗？`)) {
        act("remove_traveller", { seat_num: seat.seat_num });
        closeSeatSheet();
      }
    });
  }
  document.querySelectorAll("[data-del-rem]").forEach((btn) => {
    btn.addEventListener("click", () =>
      act("remove_reminder", { seat_num: seat.seat_num, reminder_id: btn.dataset.delRem })
    );
  });
  document.querySelectorAll("[data-add-preset]").forEach((btn) => {
    btn.addEventListener("click", () =>
      act("add_reminder", {
        seat_num: seat.seat_num,
        label: btn.dataset.addPreset,
        role_id: btn.dataset.role,
        single_round: btn.dataset.sr === "1",
      })
    );
  });
  document.getElementById("ss-rem-add").addEventListener("click", () => {
    const label = document.getElementById("ss-rem-input").value.trim();
    if (!label) return;
    act("add_reminder", {
      seat_num: seat.seat_num,
      label,
      role_id: "custom",
      single_round: document.getElementById("ss-rem-sr").checked,
    });
  });
  document.querySelectorAll("[data-priv-tpl]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const inp = document.getElementById("ss-priv-text");
      inp.value = btn.dataset.privTpl;
      inp.focus();
    });
  });
  document.getElementById("ss-priv-send").addEventListener("click", async () => {
    const inp = document.getElementById("ss-priv-text");
    const text = inp.value.trim();
    if (!text) {
      showToast("请输入提示卡内容");
      return;
    }
    try {
      await socket.sendAction("send_private_card", { seat_num: seat.seat_num, text });
      inp.value = "";
      showToast(`已向 ${seat.seat_num}号 发送私密提示卡`);
    } catch (err) {
      showToast(err.message);
    }
  });
  document.querySelectorAll("[data-pick-role]").forEach((btn) => {
    btn.addEventListener("click", () =>
      act("set_role", { seat_num: seat.seat_num, role_id: btn.dataset.pickRole })
    );
  });
  const clearRole = document.getElementById("ss-clear-role");
  if (clearRole) {
    clearRole.addEventListener("click", () =>
      act("set_role", { seat_num: seat.seat_num, role_id: null })
    );
  }
  document.querySelectorAll("[data-pick-fake]").forEach((btn) => {
    btn.addEventListener("click", () =>
      act("set_apparent_role", {
        seat_num: seat.seat_num,
        apparent_role_id: btn.dataset.pickFake,
      })
    );
  });
  const prevBtn = document.getElementById("ss-move-prev");
  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      const order = latestView.seats.map((x) => x.seat_num);
      [order[idx - 1], order[idx]] = [order[idx], order[idx - 1]];
      inspectedSeatNum = idx; // seat shifts left
      act("reorder_seats", { order });
    });
  }
  const nextBtn = document.getElementById("ss-move-next");
  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      const order = latestView.seats.map((x) => x.seat_num);
      [order[idx], order[idx + 1]] = [order[idx + 1], order[idx]];
      inspectedSeatNum = idx + 2; // seat shifts right
      act("reorder_seats", { order });
    });
  }
  const unbindBtn = document.getElementById("ss-unbind");
  if (unbindBtn) {
    unbindBtn.addEventListener("click", () => act("unbind_seat", { seat_num: seat.seat_num }));
  }
  const removeBtn = document.getElementById("ss-remove");
  if (removeBtn) {
    removeBtn.addEventListener("click", () => {
      act("remove_seat", { seat_num: seat.seat_num });
      closeSeatSheet();
    });
  }
}

// Settings Sheet (Bluffs, Red Herring, Vote Mode, Reveal On End)
function renderSettingsSheet(view) {
  const roles = view.script.roles || [];
  const goodRoles = roles.filter((r) => r.team === "townsfolk" || r.team === "outsider");
  const canEditSetup = view.phase === "lobby" || view.phase === "setup";

  const canChangeScript = view.phase === "lobby";
  const scriptOptions = availableScripts.length
    ? availableScripts
    : [{ id: view.script.id, name: view.script.name, role_count: roles.length }];

  document.getElementById("settings-sheet-body").innerHTML = `
    <div class="stack">
      <div class="card-sub">
        <div class="field" style="margin-bottom:0;">
          <label for="set-script-select">当前剧本${canChangeScript ? "（仅大厅阶段可切换）" : "（开局后不可切换）"}</label>
          <select id="set-script-select" ${canChangeScript ? "" : "disabled"}>
            ${scriptOptions
              .map(
                (sc) =>
                  `<option value="${escapeHtml(sc.id)}" ${sc.id === view.settings.script_id ? "selected" : ""}>${escapeHtml(sc.name)}${sc.role_count ? `（${sc.role_count} 角色）` : ""}</option>`
              )
              .join("")}
          </select>
        </div>
      </div>

      <div class="card-sub">
        <div style="font-size:13px; font-weight:700; margin-bottom:8px;">恶魔不在场善良身份（3个）</div>
        <div class="stack" style="gap:6px;">
          ${[0, 1, 2]
            .map((i) => {
              const val = view.bluffs[i] || "";
              return `<select class="bluff-sel" ${canEditSetup ? "" : "disabled"}>
                <option value="">-- 不在场身份 ${i + 1} --</option>
                ${goodRoles
                  .map(
                    (r) =>
                      `<option value="${r.id}" ${val === r.id ? "selected" : ""}>${escapeHtml(r.name)}（${teamLabel(r.team)}）</option>`
                  )
                  .join("")}
              </select>`;
            })
            .join("")}
        </div>
      </div>

      ${
        scriptHasRole(view, "fortune_teller") || view.red_herring_seat != null
          ? `<div class="card-sub">
              <div class="field" style="margin-bottom:0;">
                <label for="set-rh-select">占卜师干扰项（宿敌）座位</label>
                <select id="set-rh-select">
                  <option value="">无干扰项</option>
                  ${view.seats
                    .map(
                      (s) =>
                        `<option value="${s.seat_num}" ${view.red_herring_seat === s.seat_num ? "selected" : ""}>${s.seat_num}号 ${escapeHtml(s.name)}</option>`
                    )
                    .join("")}
                </select>
              </div>
            </div>`
          : ""
      }

      <div class="card-sub stack">
        <div class="field" style="margin-bottom:0;">
          <label for="set-vote-mode">投票方式</label>
          <select id="set-vote-mode">
            <option value="offline" ${view.settings.vote_mode === "offline" ? "selected" : ""}>线下举手投票（说书人记录）</option>
            <option value="phone" ${view.settings.vote_mode === "phone" ? "selected" : ""}>手机在线投票（玩家表决）</option>
          </select>
        </div>
        <label class="row" style="cursor:pointer; font-size:13px;">
          <input id="set-reveal-end" type="checkbox" style="width:18px; height:18px;" ${view.settings.reveal_on_end ? "checked" : ""} />
          <span>终局向全员公开魔典与复盘日志</span>
        </label>
        <label class="row" style="cursor:pointer; font-size:13px;">
          <input id="set-uniform-night" type="checkbox" style="width:18px; height:18px;" ${view.settings.uniform_night_cards !== false ? "checked" : ""} />
          <span>入夜首波统一随机推送选人卡</span>
        </label>
      </div>

      <div class="card-sub stack">
        <div style="font-size:13px; font-weight:700;">传奇角色（Fabled）与奇遇（Loric）</div>
        <div class="preset-pills">
          ${((view.catalog_specials && view.catalog_specials.fabled) || [])
            .map((f) => {
              const active = (view.fabled_ids || []).includes(f.id);
              return `<button type="button" class="${active ? "gold" : "secondary"} sm" data-toggle-sp="${f.id}" data-sp-on="${active ? "0" : "1"}" title="${escapeHtml(f.ability)}">${active ? "✓ " : ""}${escapeHtml(f.name)}</button>`;
            })
            .join("")}
        </div>
        <div class="preset-pills">
          ${((view.catalog_specials && view.catalog_specials.loric) || [])
            .map((l) => {
              const active = (view.loric_ids || []).includes(l.id);
              return `<button type="button" class="${active ? "ok" : "secondary"} sm" data-toggle-sp="${l.id}" data-sp-on="${active ? "0" : "1"}" title="${escapeHtml(l.ability)}">${active ? "✓ " : ""}${escapeHtml(l.name)}（奇遇）</button>`;
            })
            .join("")}
        </div>
        ${
          (view.fabled_ids || []).includes("ferryman")
            ? `<button type="button" id="set-ferryman-restore" class="warn sm" style="width:100%;">摆渡人：一键返还全员幽灵票</button>`
            : ""
        }
      </div>

      <div class="card-sub stack" style="gap:8px;">
        <button type="button" id="set-reset-game" class="primary" style="width:100%;">原班人马再来一局</button>
        <button type="button" id="set-dissolve-room" class="ghost" style="width:100%; color:#fca5a5; border:1px solid rgba(239,68,68,0.45);">${uiIcon("trash", 15)}解散房间</button>
      </div>
    </div>
  `;

  const scriptSel = document.getElementById("set-script-select");
  if (scriptSel) {
    scriptSel.addEventListener("change", (e) => {
      if (e.target.value && e.target.value !== view.settings.script_id) {
        if (window.confirm("切换剧本将清空大厅内已分配的非旅行者角色，确认切换吗？")) {
          act("change_script", { script_id: e.target.value });
        } else {
          e.target.value = view.settings.script_id;
        }
      }
    });
  }
  const body = document.getElementById("settings-sheet-body");
  body.querySelectorAll("[data-toggle-sp]").forEach((btn) => {
    btn.addEventListener("click", () => {
      act("toggle_fabled", { role_id: btn.dataset.toggleSp, enabled: btn.dataset.spOn === "1" });
    });
  });
  const ferryBtn = document.getElementById("set-ferryman-restore");
  if (ferryBtn) {
    ferryBtn.addEventListener("click", () => act("ferryman_restore_ghosts", {}));
  }
  document.getElementById("set-reset-game").addEventListener("click", () => {
    if (window.confirm("确定重置本房间并保留当前所有座位与绑定，开始新一局吗？")) {
      act("reset_game", {});
      closeSettingsSheet();
    }
  });
  document.getElementById("set-dissolve-room").addEventListener("click", () => {
    closeSettingsSheet();
    openDissolveModal();
  });
  body.querySelectorAll(".bluff-sel").forEach((sel) => {
    sel.addEventListener("change", () => {
      const bluffs = [...body.querySelectorAll(".bluff-sel")].map((s) => s.value).filter(Boolean);
      act("set_bluffs", { bluffs });
    });
  });
  const setRhSel = document.getElementById("set-rh-select");
  if (setRhSel) {
    setRhSel.addEventListener("change", (e) => {
      act("set_red_herring", { seat_num: e.target.value ? Number(e.target.value) : null });
    });
  }
  document.getElementById("set-vote-mode").addEventListener("change", (e) => {
    act("update_settings", { vote_mode: e.target.value });
  });
  document.getElementById("set-reveal-end").addEventListener("change", (e) => {
    act("update_settings", { reveal_on_end: e.target.checked });
  });
  document.getElementById("set-uniform-night").addEventListener("change", (e) => {
    act("update_settings", { uniform_night_cards: e.target.checked });
  });
}

function renderScriptSheet(view) {
  const script = view.script || {};
  document.getElementById("script-sheet-title").textContent = `剧本速查 · ${script.name || ""}`;
  const roles = script.roles || [];
  const jinxes = script.jinxes || [];
  const roleMap = new Map(roles.map((r) => [r.id, r]));
  const body = document.getElementById("script-sheet-body");

  let listHtml = "";
  if (stScriptTab === "first" || stScriptTab === "other") {
    const order = stScriptTab === "first" ? script.first_night_order || [] : script.other_night_order || [];
    listHtml = order
      .map((id, idx) => {
        if (id === "__minion_info__") {
          return `<div class="script-card"><div class="script-card-icon team-minion"><strong>${idx + 1}</strong></div><div><strong>爪牙相认（7+人局）</strong><div class="muted" style="font-size:12px;">首夜爪牙得知恶魔与其他爪牙（不含提线木偶）。</div></div></div>`;
        }
        if (id === "__demon_info__") {
          return `<div class="script-card"><div class="script-card-icon team-demon"><strong>${idx + 1}</strong></div><div><strong>恶魔信息（7+人局）</strong><div class="muted" style="font-size:12px;">恶魔得知爪牙与 3 个不在场身份（含疯子/提线木偶提醒）。</div></div></div>`;
        }
        const r = roleMap.get(id);
        if (!r) return "";
        const rem = stScriptTab === "first" ? r.first_night_reminder : r.other_night_reminder;
        return `<div class="script-card">
          <div class="script-card-icon team-${r.team}">${roleIcon(r.id, r.team, 20)}</div>
          <div style="flex:1; min-width:0;">
            <div class="row" style="margin-bottom:2px;">
              <span class="badge gold" style="font-size:10px; padding:1px 6px;">${idx + 1}</span>
              <strong style="font-size:14px;">${escapeHtml(r.name)}</strong>
              <span class="badge ${teamBadgeClass(r.team)}" style="font-size:10px; padding:1px 6px;">${teamLabel(r.team)}</span>
            </div>
            <div class="muted" style="font-size:12px;">${escapeHtml(rem || r.ability)}</div>
          </div>
        </div>`;
      })
      .join("");
  } else {
    listHtml = ["townsfolk", "outsider", "minion", "demon"]
      .map((team) => {
        const group = roles.filter((r) => r.team === team);
        if (!group.length) return "";
        return `
          <div style="margin-bottom:10px;">
            <div style="margin-bottom:6px;"><span class="badge ${teamBadgeClass(team)}">${teamLabel(team)}（${group.length}）</span></div>
            ${group
              .map(
                (r) => `
              <div class="script-card">
                <div class="script-card-icon team-${r.team}">${roleIcon(r.id, r.team, 20)}</div>
                <div style="flex:1; min-width:0;">
                  <div class="row" style="margin-bottom:2px;">
                    <strong style="font-size:14px;">${escapeHtml(r.name)}</strong>
                    ${r.first_night ? '<span class="badge gold" style="font-size:10px; padding:1px 5px;">首夜</span>' : ""}
                    ${r.other_night ? '<span class="badge" style="font-size:10px; padding:1px 5px;">他夜</span>' : ""}
                  </div>
                  <div class="muted" style="font-size:12px;">${escapeHtml(r.ability)}</div>
                </div>
              </div>`
              )
              .join("")}
          </div>`;
      })
      .join("");
  }

  const jinxHtml = jinxes.length
    ? `<div class="card-sub stack" style="margin-bottom:10px; gap:4px; border-color:rgba(245,158,11,0.45);">
        <strong style="font-size:12px; color:var(--warn);">相克规则（灯神 · ${jinxes.length} 条）</strong>
        ${jinxes
          .map(
            (j) => `<div class="muted" style="font-size:12px;"><strong>${escapeHtml(j.role1_name || j.role1)} + ${escapeHtml(j.role2_name || j.role2)}：</strong>${escapeHtml(j.reason)}</div>`
          )
          .join("")}
      </div>`
    : "";

  body.innerHTML = `
    <div class="space-between" style="margin-bottom:8px;">
      <span class="muted" style="font-size:12px;">${escapeHtml(script.name || "")}</span>
      <a href="${escapeHtml(apiUrl(`/wiki?tab=scripts&script=${encodeURIComponent(script.id || "trouble_brewing")}`))}" target="_blank" rel="noopener" class="badge gold" style="text-decoration:none; font-size:11px;">打开完整规则百科 ↗</a>
    </div>
    <div class="segmented" style="margin-bottom:10px;">
      <button type="button" class="seg-btn ${stScriptTab === "roles" ? "active" : ""}" data-st-stab="roles">角色能力</button>
      <button type="button" class="seg-btn ${stScriptTab === "first" ? "active" : ""}" data-st-stab="first">首夜顺序</button>
      <button type="button" class="seg-btn ${stScriptTab === "other" ? "active" : ""}" data-st-stab="other">他夜顺序</button>
    </div>
    ${jinxHtml}
    ${listHtml}
  `;
  body.querySelectorAll("[data-st-stab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      stScriptTab = btn.dataset.stStab;
      renderScriptSheet(latestView);
    });
  });
}

function renderLogsSheet(view) {
  const logs = (view.logs || []).slice().reverse();
  document.getElementById("logs-sheet-body").innerHTML = logs.length
    ? `<div class="log-list">
        ${logs
          .map(
            (l) => `
          <div class="log-item ${l.visibility === "public" ? "public" : ""}">
            <div class="row" style="margin-bottom:2px;">
              <span class="badge ${l.visibility === "public" ? "gold" : ""}" style="font-size:10px; padding:1px 6px;">${escapeHtml(l.round_label)}</span>
            </div>
            <div>${escapeHtml(l.text)}</div>
          </div>`
          )
          .join("")}
      </div>`
    : `<div class="muted" style="text-align:center; padding:24px 0;">暂无复盘日志</div>`;
}

function render(view) {
  latestView = view;
  saveRecentRoom({ code: view.code, role: "st", scriptName: view.script?.name || "" });

  document.getElementById("st-auth-card").classList.add("hidden");
  document.getElementById("st-main").classList.remove("hidden");
  document.getElementById("st-mobile-nav").classList.remove("hidden");

  document.body.classList.toggle("theme-night", view.phase === "night");
  document.body.classList.toggle("theme-day", view.phase === "day" || view.phase === "dawn");

  document.getElementById("st-code-chip").textContent = view.code;
  document.getElementById("btn-undo").disabled = !view.can_undo;
  document.getElementById("btn-redo").disabled = !view.can_redo;
  document.getElementById("st-meta").textContent = `${view.script.name} · ${view.seats.length}人 · ${view.settings.vote_mode === "phone" ? "手机投票" : "线下举手"}`;

  const phaseEl = document.getElementById("st-phase");
  phaseEl.textContent = phaseLabel(view.phase, view.day_num, view.night_num);
  phaseEl.className = `phase-chip ${view.phase === "night" ? "is-night" : view.phase === "day" || view.phase === "dawn" ? "is-day" : view.phase === "ended" ? "is-ended" : ""}`;

  renderAlertsStrip(view);
  renderBoard(view);
  renderDock(view);

  if (!seatSheet.classList.contains("hidden") && inspectedSeatNum !== null) {
    renderSeatSheet(view);
  }
  if (!settingsSheet.classList.contains("hidden")) {
    renderSettingsSheet(view);
  }
  if (!logsSheet.classList.contains("hidden")) {
    renderLogsSheet(view);
  }
  if (!scriptSheet.classList.contains("hidden")) {
    renderScriptSheet(view);
  }
}

function startSocket() {
  if (socket) socket.close();
  socket = createRoomSocket({
    code,
    role: "st",
    getToken,
    onState: render,
    onStatus: (text, state) => {
      const dot = document.getElementById("st-ws-dot");
      dot.className = `ws-dot ${state}`;
      dot.title = text;
    },
    onAuthError: (msg) => {
      localStorage.removeItem(TOKEN_KEY);
      document.getElementById("st-main").classList.add("hidden");
      document.getElementById("st-mobile-nav").classList.add("hidden");
      document.getElementById("st-closed-card").classList.add("hidden");
      document.getElementById("st-auth-card").classList.remove("hidden");
      showToast(msg);
    },
    onRoomClosed: (reason) => {
      showStRoomClosed(reason);
      showToast(reason);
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

syncMobilePane();
loadCandidates();
loadAvailableScripts();
if (getToken()) {
  startSocket();
} else {
  document.getElementById("st-auth-card").classList.remove("hidden");
}
