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

const PRESET_REMINDERS = [
  { label: "中毒", role_id: "poisoner", single_round: true },
  { label: "被保护", role_id: "monk", single_round: true },
  { label: "醉酒", role_id: "custom", single_round: false },
  { label: "主人", role_id: "butler", single_round: false },
  { label: "死亡", role_id: "imp", single_round: true },
  { label: "今日处决", role_id: "undertaker", single_round: true },
  { label: "已用技能", role_id: "custom", single_round: false },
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

// Inject static header/nav icons
document.getElementById("btn-toggle-view").innerHTML = uiIcon("list", 18);
document.getElementById("btn-open-qr").innerHTML = uiIcon("qr", 18);
document.getElementById("btn-open-settings").innerHTML = uiIcon("settings", 18);
document.getElementById("btn-open-logs").innerHTML = uiIcon("scroll", 18);
document.getElementById("nav-ico-board").innerHTML = uiIcon("circle", 20);
document.getElementById("nav-ico-dock").innerHTML = uiIcon("grimoire", 20);
document.getElementById("seat-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("settings-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("logs-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("qr-modal-close").innerHTML = uiIcon("close", 18);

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
const qrModal = document.getElementById("qr-modal");

const closeSeatSheet = () => {
  inspectedSeatNum = null;
  seatSheet.classList.add("hidden");
};
const closeSettingsSheet = () => settingsSheet.classList.add("hidden");
const closeLogsSheet = () => logsSheet.classList.add("hidden");
const closeQrModal = () => qrModal.classList.add("hidden");

bindSheetClose(seatSheet, closeSeatSheet);
bindSheetClose(settingsSheet, closeSettingsSheet);
bindSheetClose(logsSheet, closeLogsSheet);
bindSheetClose(qrModal, closeQrModal);

document.getElementById("seat-sheet-close").addEventListener("click", closeSeatSheet);
document.getElementById("settings-sheet-close").addEventListener("click", closeSettingsSheet);
document.getElementById("logs-sheet-close").addEventListener("click", closeLogsSheet);
document.getElementById("qr-modal-close").addEventListener("click", closeQrModal);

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

// QR / LAN Base URL selector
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

  if (view.setup_warnings && view.setup_warnings.length > 0 && (view.phase === "lobby" || view.phase === "setup")) {
    items.push(`
      <div class="alert-bar">
        <span>${uiIcon("warn", 15)} <strong>配牌提示：</strong>${view.setup_warnings.map(escapeHtml).join("；")}</span>
      </div>
    `);
  }

  const sr = view.single_round_reminders || [];
  if (sr.length > 0 && (view.phase === "night" || view.phase === "dawn" || view.phase === "day")) {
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
        <span>${uiIcon("warn", 15)} ${view.day_alerts.map(escapeHtml).join("；")}</span>
      </div>
    `);
  }

  if (view.win_suggestion && view.phase !== "ended") {
    items.push(`
      <div class="alert-bar crimson">
        <span>${uiIcon("crown", 15)} <strong>胜负建议：</strong>${escapeHtml(view.win_suggestion.reason)}</span>
        <button type="button" id="btn-accept-win" class="primary sm">确认结束游戏</button>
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
    const sub = dist.supported
      ? `推荐 镇${dist.expected.townsfolk} / 外${dist.expected.outsider} / 爪${dist.expected.minion} / 魔${dist.expected.demon}`
      : `当前 ${n} 人（支持 5–15 人）`;
    return `
      <div style="color:var(--gold);">${uiIcon("grimoire", 26)}</div>
      <div class="circle-center-title">准备大厅 · ${n} 人</div>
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

        return `
          <button type="button" class="token-wrap" data-seat-click="${s.seat_num}">
            ${shroud}
            <div class="token-disc ${teamCls} ${deadCls} ${wakingCls} ${blockCls}">
              ${s.role_id ? roleIcon(s.role_id, s.team, 22) : `<span class="token-seat-num" style="font-size:16px;">?</span>`}
              <span class="token-role-name">${escapeHtml(s.role_name || "未分配")}</span>
              ${s.role_id === "drunk" && s.apparent_role_name ? `<span class="token-sub-tag">伪:${escapeHtml(s.apparent_role_name)}</span>` : ""}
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
                  ${s.role_id === "drunk" && s.apparent_role_name ? `<span class="badge warn" style="font-size:10px;">以为:${escapeHtml(s.apparent_role_name)}</span>` : ""}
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

// Phase-contextual Control Dock
function renderDock(view) {
  const dock = document.getElementById("st-dock");
  const navDot = document.getElementById("nav-dock-dot");

  if (view.phase === "lobby" || view.phase === "setup") {
    navDot.classList.add("hidden");
    const dist = computeExpectedCounts(view.seats, view.script);
    const allAssigned = view.seats.length >= 5 && view.seats.every((s) => !!s.role_id);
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
        <span class="badge gold">${view.seats.length} / 15 人</span>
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
        <button type="button" id="d-open-bluffs" class="ghost sm" style="width:100%;">${uiIcon("settings", 14)}调整不在场身份 / 干扰项</button>
      </div>
    `;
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
    const choices = submitted ? actorSeat.current_choose.choices : stState.choices || [];
    const sug = stState.suggestion;

    // Preserve ST edits unless step or suggestion changed
    const nextDraftKey = `${step.step_id}:${sug ? JSON.stringify(sug.text) + JSON.stringify(sug.false_text) : ""}`;
    if (nightDraftKey !== nextDraftKey) {
      nightDraftKey = nextDraftKey;
      if (sug) {
        if (!sug.reliable && sug.false_text) {
          nightDraftMode = "false";
          nightDraftText = sug.false_text;
        } else {
          nightDraftMode = "true";
          nightDraftText = sug.text || "";
        }
      } else {
        nightDraftMode = "default";
        nightDraftText = "";
      }
    }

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
          <button type="button" id="n-push-choose" class="secondary" style="flex:1;">推送选人卡给玩家</button>
          <span class="badge ${submitted ? "ok" : stState.pushed ? "warn" : ""}">${submitted ? "已提交" : stState.pushed ? "等待中" : "未推送"}</span>
        </div>

        <div class="row-nowrap">
          <span class="night-step-num">2</span>
          <button type="button" id="n-confirm-choice" class="warn" style="flex:1;">确认目标并生成建议</button>
        </div>
        <div class="muted" style="padding-left:30px; font-size:12px;">
          目标回显：${choices.length ? choices.map((c) => `<span class="badge gold">${c}号</span>`).join(" ") : "等待玩家选人（或直接点第2步）"}
        </div>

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
                <div class="segmented">
                  <button type="button" class="seg-btn ${nightDraftMode === "true" ? "active" : ""}" data-sug-mode="true">真实建议</button>
                  ${sug.false_text ? `<button type="button" class="seg-btn ${nightDraftMode === "false" ? "active" : ""}" data-sug-mode="false">错误建议</button>` : ""}
                  ${sug.alt_text ? `<button type="button" class="seg-btn ${nightDraftMode === "alt" ? "active" : ""}" data-sug-mode="alt">${escapeHtml(sug.alt_label || "误登记")}</button>` : ""}
                </div>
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
    document.getElementById("n-confirm-choice").addEventListener("click", () => act("confirm_choice", { step_id: step.step_id }));
    document.getElementById("n-skip").addEventListener("click", () => act("skip_step", { step_id: step.step_id }));

    const ta = document.getElementById("n-info-text");
    ta.addEventListener("input", () => {
      nightDraftText = ta.value;
    });
    dock.querySelectorAll("[data-sug-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        nightDraftMode = btn.dataset.sugMode;
        if (nightDraftMode === "true") nightDraftText = sug.text || "";
        else if (nightDraftMode === "false") nightDraftText = sug.false_text || "";
        else if (nightDraftMode === "alt") nightDraftText = sug.alt_text || "";
        renderDock(latestView);
      });
    });
    document.getElementById("n-send-info").addEventListener("click", () => {
      act("send_info", { step_id: step.step_id, text: ta.value.trim() });
    });
    return;
  }

  if (view.phase === "dawn") {
    navDot.classList.remove("hidden");
    const pendingSet = new Set(view.pending_deaths || []);
    dock.innerHTML = `
      <h3 style="margin:0 0 8px; display:flex; align-items:center; gap:6px;">${uiIcon("sun", 18)} 黎明死亡确认</h3>
      <div class="muted" style="margin-bottom:8px;">点选今晚最终死亡的玩家；公开前不会同步给玩家与大屏。</div>
      ${(view.pending_dawn_notes || []).map((n) => `<div class="badge warn" style="margin-bottom:4px; white-space:normal;">${escapeHtml(n)}</div>`).join("")}
      <div class="choice-grid">
        ${view.seats
          .map(
            (s) => `
          <button type="button" class="choice-btn ${pendingSet.has(s.seat_num) ? "danger-selected" : ""}" data-dawn-seat="${s.seat_num}">
            <strong style="color:var(--gold);">#${s.seat_num}</strong>
            <span>${escapeHtml(s.name)}</span>
            ${s.alive ? "" : `<span class="muted" style="font-size:10px;">已死</span>`}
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
          voteBox = `
            <div class="card-sub stack" style="margin-top:8px;">
              <div><strong>线下记票：</strong>${nom.nominator}号 提名 ${nom.nominee}号（需 ${nom.threshold} 票）</div>
              <div class="choice-grid" style="margin:2px 0;">
                ${view.seats
                  .map((s) => {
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
          voteBox = `
            <div class="card-sub stack" style="margin-top:8px;">
              <div class="space-between">
                <strong>手机投票：${nom.nominator}→${nom.nominee}</strong>
                <span class="badge gold">${nom.yes_seats.length} / ${nom.threshold} 票</span>
              </div>
              <div class="progress-bar"><div class="progress-fill" style="width:${pct}%;"></div></div>
              <div class="muted">已表决 ${nom.voted_seats.length} 人 · 赞成：${nom.yes_seats.map((n) => `${n}号`).join("、") || "暂无"}</div>
              <div class="row">
                ${!nom.open ? `<button type="button" id="d-open-vote" class="gold" style="flex:1;">开启手机投票</button>` : ""}
                <button type="button" id="d-close-vote" class="warn" style="flex:1;">结束投票并计票</button>
              </div>
            </div>
          `;
        }
      }

      subHtml = `
        <div class="card-sub stack">
          <strong>发起提名</strong>
          <div class="row-nowrap">
            <select id="d-nominator" style="flex:1;">${seatOpts}</select>
            <span class="muted">提名</span>
            <select id="d-nominee" style="flex:1;">${seatOpts}</select>
          </div>
          <button type="button" id="d-nominate" class="warn" style="width:100%;">${uiIcon("hand", 16)}发起提名</button>
        </div>
        ${voteBox}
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
              ${view.seats.map((s) => `<option value="${s.seat_num}" ${view.on_the_block_seat === s.seat_num ? "selected" : ""}>${s.seat_num}号 ${escapeHtml(s.name)}</option>`).join("")}
            </select>
            <button type="button" id="d-execute" class="primary">${uiIcon("sword", 15)}执行处决</button>
          </div>
        </div>
        <div class="card-sub stack">
          <strong>猎手公开开枪</strong>
          <div class="row-nowrap">
            <select id="d-slayer-shooter" style="flex:1;">${seatOpts}</select>
            <span class="muted">射向</span>
            <select id="d-slayer-target" style="flex:1;">${seatOpts}</select>
          </div>
          <button type="button" id="d-slayer-btn" class="secondary" style="width:100%;">${uiIcon("target", 16)}记录猎手开枪</button>
        </div>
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
      <div class="space-between" style="margin-bottom:10px;">
        <h3 style="margin:0; font-size:16px; display:flex; align-items:center; gap:6px;">${uiIcon("sun", 18)} 第 ${view.day_num} 天</h3>
        <button type="button" id="d-go-night" class="secondary sm">${uiIcon("moon", 14)}进入夜晚</button>
      </div>
      <div class="segmented" style="margin-bottom:10px;">
        <button type="button" class="seg-btn ${daySubTab === "nom" ? "active" : ""}" data-dsub="nom">提名投票</button>
        <button type="button" class="seg-btn ${daySubTab === "exec" ? "active" : ""}" data-dsub="exec">处决与技能</button>
        <button type="button" class="seg-btn ${daySubTab === "end" ? "active" : ""}" data-dsub="end">结束对局</button>
      </div>
      <div class="stack">${subHtml}</div>
    `;

    document.getElementById("d-go-night").addEventListener("click", () => act("start_night", {}));
    dock.querySelectorAll("[data-dsub]").forEach((btn) => {
      btn.addEventListener("click", () => {
        daySubTab = btn.dataset.dsub;
        renderDock(latestView);
      });
    });

    if (daySubTab === "nom") {
      document.getElementById("d-nominate").addEventListener("click", () => {
        offlineVoteYes = new Set();
        act("nominate", {
          nominator: Number(document.getElementById("d-nominator").value),
          nominee: Number(document.getElementById("d-nominee").value),
        });
      });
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
      const openBtn = document.getElementById("d-open-vote");
      if (openBtn) openBtn.addEventListener("click", () => act("open_vote", {}));
      const closeBtn = document.getElementById("d-close-vote");
      if (closeBtn) closeBtn.addEventListener("click", () => act("close_vote", {}));
    } else if (daySubTab === "exec") {
      document.getElementById("d-execute").addEventListener("click", () => {
        act("execute", { seat_num: Number(document.getElementById("d-exec-seat").value) });
      });
      document.getElementById("d-slayer-btn").addEventListener("click", () => {
        act("slayer_shot", {
          shooter: Number(document.getElementById("d-slayer-shooter").value),
          target: Number(document.getElementById("d-slayer-target").value),
        });
      });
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
    </div>
  `;
  document.getElementById("end-exp-txt").addEventListener("click", () => downloadLog("text"));
  document.getElementById("end-exp-json").addEventListener("click", () => downloadLog("json"));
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
  const isRH = view.red_herring_seat === seat.seat_num;

  document.getElementById("seat-sheet-title").innerHTML =
    `<span class="badge gold">#${seat.seat_num}</span> ${escapeHtml(seat.name)}`;

  const roleSection = canEditSetup
    ? ["townsfolk", "outsider", "minion", "demon"]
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
                  <button type="button" class="role-pick-btn team-${team} ${seat.role_id === r.id ? "active" : ""}" data-pick-role="${r.id}">
                    ${roleIcon(r.id, team, 18)}
                    <span>${escapeHtml(r.name)}</span>
                  </button>`
                  )
                  .join("")}
              </div>
            </div>
          `;
        })
        .join("")
    : `<div class="card-sub row">${roleIcon(seat.role_id, seat.team, 24)}<strong>${escapeHtml(seat.role_name || "未分配")}</strong><span class="badge ${teamBadgeClass(seat.team)}">${teamLabel(seat.team)}</span></div>`;

  const drunkSection =
    seat.role_id === "drunk" && canEditSetup
      ? `<div class="card-sub" style="margin-top:10px;">
          <div style="font-size:12px; font-weight:700; color:var(--gold); margin-bottom:4px;">酒鬼以为的镇民角色</div>
          <div class="role-grid">
            ${roles
              .filter((r) => r.team === "townsfolk")
              .map(
                (r) => `
              <button type="button" class="role-pick-btn team-townsfolk ${seat.apparent_role_id === r.id ? "active" : ""}" data-pick-fake="${r.id}">
                ${roleIcon(r.id, "townsfolk", 16)}
                <span>${escapeHtml(r.name)}</span>
              </button>`
              )
              .join("")}
          </div>
        </div>`
      : "";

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
        <button type="button" id="ss-toggle-rh" class="${isRH ? "gold" : "secondary"} sm">
          ${isRH ? "取消占卜师干扰项" : "设为占卜师干扰项"}
        </button>
      </div>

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
          ${PRESET_REMINDERS.map(
            (p) => `<button type="button" class="secondary sm" data-add-preset="${escapeHtml(p.label)}" data-role="${p.role_id}" data-sr="${p.single_round ? "1" : "0"}">+ ${escapeHtml(p.label)}</button>`
          ).join("")}
        </div>
        <div class="row-nowrap" style="margin-top:8px;">
          <input id="ss-rem-input" type="text" placeholder="自定义标记名..." style="flex:1; padding:7px 10px; font-size:13px;" />
          <label class="row-nowrap muted" style="font-size:11px; gap:4px; white-space:nowrap;">
            <input id="ss-rem-sr" type="checkbox" style="width:auto;" />单回合
          </label>
          <button type="button" id="ss-rem-add" class="gold sm">添加</button>
        </div>
      </div>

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
  document.getElementById("ss-toggle-rh").addEventListener("click", () => {
    act("set_red_herring", { seat_num: isRH ? null : seat.seat_num });
  });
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
      act("set_drunk_fake", {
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

  document.getElementById("settings-sheet-body").innerHTML = `
    <div class="stack">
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

      <div class="card-sub">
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
      </div>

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
      </div>
    </div>
  `;

  const body = document.getElementById("settings-sheet-body");
  body.querySelectorAll(".bluff-sel").forEach((sel) => {
    sel.addEventListener("change", () => {
      const bluffs = [...body.querySelectorAll(".bluff-sel")].map((s) => s.value).filter(Boolean);
      act("set_bluffs", { bluffs });
    });
  });
  document.getElementById("set-rh-select").addEventListener("change", (e) => {
    act("set_red_herring", { seat_num: e.target.value ? Number(e.target.value) : null });
  });
  document.getElementById("set-vote-mode").addEventListener("change", (e) => {
    act("update_settings", { vote_mode: e.target.value });
  });
  document.getElementById("set-reveal-end").addEventListener("change", (e) => {
    act("update_settings", { reveal_on_end: e.target.checked });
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

syncMobilePane();
loadCandidates();
if (getToken()) {
  startSocket();
} else {
  document.getElementById("st-auth-card").classList.remove("hidden");
}
