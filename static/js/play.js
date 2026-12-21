import { renderTownSquareRing } from "./circle.js";
import {
  apiFetch,
  apiUrl,
  bindReveal,
  createRoomSocket,
  escapeHtml,
  phaseLabel,
  removeRecentRoom,
  requestWakeLock,
  saveRecentRoom,
  showToast,
  teamBadgeClass,
  teamLabel,
  vibrateCard,
} from "./common.js";
import { roleIcon, uiIcon } from "./icons.js";

const code = window.BOTC.code;
const TOKEN_KEY = `botc.player.${code}`;
const NOTES_KEY = `botc.notes.${code}`;

let socket = null;
let latestView = null;
let activeTab = "home";
let squareMode = "circle";
let scriptViewMode = "roles"; // "roles" | "first" | "other"
let scriptFilter = "all";
let selectedTargets = [];
let lastChooseStepId = null;
let lastInfoCardId = null;
let lastVibratedTimerEnd = null;
let pTimerHandle = null;

// Inject icons
document.getElementById("p-join-crest").innerHTML = uiIcon("clocktower", 26);
document.getElementById("p-moon-icon").innerHTML = uiIcon("moon", 28);
document.getElementById("p-wax-icon").innerHTML = uiIcon("eye", 24);
document.getElementById("p-hist-ico").innerHTML = uiIcon("scroll", 15);
document.getElementById("p-sq-toggle").innerHTML = uiIcon("list", 18);
document.getElementById("p-nav-home").innerHTML = uiIcon("idcard", 20);
document.getElementById("p-nav-square").innerHTML = uiIcon("circle", 20);
document.getElementById("p-nav-script").innerHTML = uiIcon("book", 20);
document.getElementById("p-nav-notes").innerHTML = uiIcon("note", 20);

function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

function loadNotes() {
  try {
    return JSON.parse(localStorage.getItem(NOTES_KEY) || "{}");
  } catch (_) {
    return {};
  }
}

function saveNotes(notes) {
  localStorage.setItem(NOTES_KEY, JSON.stringify(notes));
}

function switchTab(name) {
  activeTab = name;
  document.querySelectorAll("#p-bottom-nav .nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === name);
  });
  ["home", "square", "script", "notes"].forEach((t) => {
    document.getElementById(`tab-${t}`).classList.toggle("hidden", t !== name);
  });
}

document.querySelectorAll("#p-bottom-nav .nav-item").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.getElementById("p-sq-toggle").addEventListener("click", () => {
  squareMode = squareMode === "circle" ? "list" : "circle";
  document.getElementById("p-sq-toggle").innerHTML = uiIcon(
    squareMode === "circle" ? "list" : "circle",
    18
  );
  if (latestView) renderSquare(latestView);
});

document.querySelectorAll("#p-script-view .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    scriptViewMode = btn.dataset.sview;
    document.querySelectorAll("#p-script-view .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.sview === scriptViewMode);
    });
    document.getElementById("p-script-filter").classList.toggle("hidden", scriptViewMode !== "roles");
    if (latestView) renderScriptRef(latestView);
  });
});

document.querySelectorAll("#p-script-filter .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    scriptFilter = btn.dataset.team;
    document.querySelectorAll("#p-script-filter .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.team === scriptFilter);
    });
    if (latestView) renderScriptRef(latestView);
  });
});

document.getElementById("p-notes-clear").addEventListener("click", () => {
  if (window.confirm("确定清空所有座位笔记吗？")) {
    saveNotes({});
    if (latestView) renderNotes(latestView);
  }
});

function updatePlayerTimer() {
  const banner = document.getElementById("p-timer-banner");
  if (!banner || !latestView || !latestView.timer_ends_at) {
    if (banner) banner.classList.add("hidden");
    return;
  }
  const diff = Math.max(0, Math.ceil(latestView.timer_ends_at - Date.now() / 1000));
  const m = String(Math.floor(diff / 60)).padStart(2, "0");
  const s = String(diff % 60).padStart(2, "0");
  banner.classList.remove("hidden");
  banner.innerHTML = `<span>${uiIcon("clock", 15)} <strong>${escapeHtml(latestView.timer_label || "讨论倒计时")}：</strong>${diff > 0 ? `${m}:${s}` : "时间到！"}</span>`;
  if (diff === 0 && lastVibratedTimerEnd !== latestView.timer_ends_at) {
    lastVibratedTimerEnd = latestView.timer_ends_at;
    vibrateCard();
  }
}

if (pTimerHandle) clearInterval(pTimerHandle);
pTimerHandle = setInterval(updatePlayerTimer, 1000);

function renderGrimoireTable(grimoire) {
  if (!Array.isArray(grimoire) || !grimoire.length) return "";
  return `
    <div class="table-wrap" style="margin-top:8px; max-height:220px; overflow:auto;">
      <table>
        <thead><tr><th>号</th><th>玩家</th><th>状态</th><th>角色</th><th>标记</th></tr></thead>
        <tbody>
          ${grimoire
            .map((g) => {
              const aliveKnown = typeof g.alive === "boolean";
              const statusTxt = !aliveKnown
                ? "-"
                : g.alive
                ? "活"
                : g.ghost_vote_used
                ? "死·无票"
                : "死·有票";
              return `
            <tr>
              <td>${g.seat_num}</td>
              <td>${escapeHtml(g.name)}</td>
              <td>${statusTxt}</td>
              <td>${escapeHtml(g.role_name)}</td>
              <td>${escapeHtml((g.reminders || []).join(","))}</td>
            </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    </div>`;
}

function showPlayerRoomClosed(reason) {
  localStorage.removeItem(TOKEN_KEY);
  removeRecentRoom(code);
  document.getElementById("p-main").classList.add("hidden");
  document.getElementById("p-bottom-nav").classList.add("hidden");
  document.getElementById("p-rename-btn").classList.add("hidden");
  document.getElementById("p-join-card").classList.add("hidden");
  const reasonEl = document.getElementById("p-closed-reason");
  if (reasonEl) reasonEl.textContent = reason || "该房间已被解散或因长时间闲置自动销毁。";
  document.getElementById("p-closed-card").classList.remove("hidden");
}

async function loadPublicMeta() {
  const metaEl = document.getElementById("p-join-meta");
  const seatField = document.getElementById("p-seat-field");
  const seatSel = document.getElementById("p-seat-select");
  const nameInput = document.getElementById("p-name");
  const submitBtn = document.getElementById("p-join-submit");
  const backHome = document.getElementById("p-back-home");
  backHome.href = apiUrl("/") || "/";
  try {
    const pub = await apiFetch(`/api/v1/rooms/${encodeURIComponent(code)}/public`);
    const boundCount = pub.seats.filter((s) => s.bound).length;
    const unboundSeats = pub.seats.filter((s) => !s.bound);
    metaEl.textContent =
      `剧本：${pub.script?.name || ""} · 已入座 ${boundCount} 人（空座 ${unboundSeats.length} 个）`;
    nameInput.disabled = false;
    seatSel.disabled = false;
    submitBtn.disabled = false;
    backHome.classList.add("hidden");

    if (unboundSeats.length > 0) {
      seatField.classList.remove("hidden");
      const opts = [];
      if (pub.phase === "lobby" && pub.seats.length < 15) {
        opts.push(`<option value="">自动分配（优先空座或新座）</option>`);
      }
      for (const s of unboundSeats) {
        opts.push(`<option value="${s.seat_num}">${s.seat_num}号 ${escapeHtml(s.name)}（空座）</option>`);
      }
      seatSel.innerHTML = opts.join("");
    } else {
      seatField.classList.add("hidden");
      seatSel.innerHTML = "";
    }
  } catch (err) {
    if ((err.message || "").includes("不存在") || (err.message || "").includes("已解散")) {
      showPlayerRoomClosed(err.message || "房间不存在或已解散");
      return;
    }
    metaEl.textContent = err.message || "房间不存在或已解散";
    seatField.classList.add("hidden");
    nameInput.disabled = true;
    seatSel.disabled = true;
    submitBtn.disabled = true;
    backHome.classList.remove("hidden");
  }
}

document.getElementById("p-rename-btn").addEventListener("click", async () => {
  if (!latestView || !socket) return;
  const next = window.prompt("输入你的新昵称（最多 24 字）", latestView.me.name || "");
  if (next === null) return;
  const trimmed = next.trim();
  if (!trimmed) {
    showToast("昵称不能为空");
    return;
  }
  try {
    await socket.sendAction("rename", { name: trimmed });
    showToast("昵称已更新");
  } catch (err) {
    showToast(err.message);
  }
});

function renderNightCards(view) {
  const me = view.me;
  const isNight = view.phase === "night";
  const curtainEl = document.getElementById("p-night-curtain");
  const dayHomeEl = document.getElementById("p-day-home");
  const waitEl = document.getElementById("p-night-wait");
  const chooseEl = document.getElementById("p-night-choose");
  const infoEl = document.getElementById("p-night-info");

  curtainEl.classList.toggle("hidden", !isNight);
  dayHomeEl.classList.toggle("hidden", isNight);

  if (!isNight) return;

  const choose = me.current_choose;
  const info = me.current_info;

  if (choose && !choose.submitted) {
    if (lastChooseStepId !== choose.step_id) {
      lastChooseStepId = choose.step_id;
      selectedTargets = [];
      vibrateCard();
    }
    chooseEl.classList.remove("hidden");
    const validSeats = view.seats.filter((s) => {
      if (!choose.allow_self && s.seat_num === me.seat_num) return false;
      if (!choose.allow_dead && !s.alive) return false;
      if (choose.allow_traveller === false && s.is_traveller) return false;
      return true;
    });
    chooseEl.innerHTML = `
      <div style="font-weight:700; font-size:16px; margin-bottom:4px;">夜晚行动</div>
      <div class="muted" style="margin-bottom:8px;">${escapeHtml(choose.text)}（选 ${choose.count} 人）</div>
      <div class="choice-grid">
        ${validSeats
          .map(
            (s) => `
          <button type="button" class="choice-btn ${selectedTargets.includes(s.seat_num) ? "selected" : ""}" data-pick="${s.seat_num}">
            <strong>#${s.seat_num}</strong>
            <span>${escapeHtml(s.name)}</span>
            ${s.alive ? "" : `<span style="font-size:10px;">(死)</span>`}
          </button>`
          )
          .join("")}
      </div>
      <button type="button" id="p-submit-choose" class="lg" style="width:100%; margin-top:6px;" ${selectedTargets.length === choose.count ? "" : "disabled"}>确认选择</button>
    `;
    chooseEl.querySelectorAll("[data-pick]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sn = Number(btn.dataset.pick);
        if (selectedTargets.includes(sn)) {
          selectedTargets = selectedTargets.filter((x) => x !== sn);
        } else {
          if (choose.count === 1) selectedTargets = [sn];
          else if (selectedTargets.length < choose.count) selectedTargets.push(sn);
        }
        renderNightCards(latestView);
      });
    });
    document.getElementById("p-submit-choose").addEventListener("click", async () => {
      try {
        await socket.sendAction("submit_choice", { choices: selectedTargets });
      } catch (err) {
        showToast(err.message);
      }
    });
  } else {
    chooseEl.classList.add("hidden");
  }

  if (info && !info.acknowledged) {
    if (lastInfoCardId !== info.id) {
      lastInfoCardId = info.id;
      vibrateCard();
    }
    infoEl.classList.remove("hidden");
    let extraHtml = "";
    if (info.extra && Array.isArray(info.extra.grimoire)) {
      extraHtml = renderGrimoireTable(info.extra.grimoire);
    }
    infoEl.innerHTML = `
      <div style="font-weight:700; font-size:15px; margin-bottom:8px;">今晚信息</div>
      <div id="p-info-reveal" class="reveal-box" style="margin-bottom:12px; min-height:110px;">
        <div class="reveal-content">
          ${info.messages.map((m) => `<div style="margin-bottom:6px;">${escapeHtml(m)}</div>`).join("")}
          ${extraHtml}
        </div>
        <div class="reveal-overlay">
          <span>长按查看今晚信息</span>
        </div>
      </div>
      <button type="button" id="p-ack-info" class="lg" style="width:100%;">我已知晓</button>
    `;
    bindReveal(document.getElementById("p-info-reveal"));
    document.getElementById("p-ack-info").addEventListener("click", async () => {
      try {
        await socket.sendAction("ack_info", {});
      } catch (err) {
        showToast(err.message);
      }
    });
  } else {
    infoEl.classList.add("hidden");
  }

  const showWait = !(choose && !choose.submitted) && !(info && !info.acknowledged);
  waitEl.classList.toggle("hidden", !showWait);
}

function renderSquare(view) {
  const ringEl = document.getElementById("p-sq-ring");
  const listEl = document.getElementById("p-sq-list");
  ringEl.classList.toggle("hidden", squareMode !== "circle");
  listEl.classList.toggle("hidden", squareMode !== "list");

  const aliveCount = view.seats.filter((s) => s.alive).length;
  const threshold = Math.max(1, Math.ceil(aliveCount / 2));

  if (squareMode === "circle") {
    renderTownSquareRing({
      container: ringEl,
      seats: view.seats,
      compact: true,
      centerHtml: `
        <div class="circle-center-title">${escapeHtml(phaseLabel(view.phase, view.day_num, view.night_num))}</div>
        <div class="circle-center-sub">存活 ${aliveCount} / ${view.seats.length}<br/>过半需 ${threshold} 票</div>
      `,
      renderToken: (s) => {
        const isMe = s.seat_num === view.me.seat_num;
        const deadCls = s.alive ? "" : "is-dead";
        const blockCls = view.on_the_block_seat === s.seat_num ? "is-on-block" : "";
        const selCls = isMe ? "is-selected" : "";
        const shroud = s.alive ? "" : `<div class="token-shroud">${uiIcon("shroud", 18)}</div>`;
        const ghost = s.alive
          ? ""
          : `<div class="token-ghost ${s.ghost_vote_used ? "used" : ""}">${uiIcon("ghost", 9)}</div>`;
        const teamCls = s.is_traveller ? "team-traveller" : "team-public";
        const travTag = s.is_traveller && s.traveller_role_name
          ? `<span class="token-role-name" style="color:#e9d5ff;">${escapeHtml(s.traveller_role_name)}</span>`
          : "";
        return `
          <div class="token-wrap">
            ${shroud}
            <div class="token-disc ${teamCls} ${deadCls} ${blockCls} ${selCls}">
              <span class="token-seat-num" style="font-size:15px;">${s.seat_num}</span>
              ${travTag || (isMe ? `<span class="token-role-name" style="color:#86efac;">我</span>` : "")}
              ${ghost}
              <span class="token-online-dot ${s.online ? "" : "offline"}"></span>
            </div>
            <div class="token-seat-plate">${escapeHtml(s.name)}</div>
          </div>
        `;
      },
    });
  } else {
    listEl.innerHTML = `<div class="seat-list">
      ${view.seats
        .map(
          (s) => `
        <div class="seat-list-row ${s.alive ? "" : "is-dead"}">
          <div class="seat-mini-disc"><span class="mono" style="font-size:13px; color:var(--gold);">${s.seat_num}</span></div>
          <div class="seat-list-info">
            <div class="seat-list-name">${escapeHtml(s.name)} ${s.seat_num === view.me.seat_num ? '<span class="badge ok" style="font-size:10px;">我</span>' : ""} ${s.is_traveller ? `<span class="badge traveller" style="font-size:10px;">${escapeHtml(s.traveller_role_name || "旅行者")}</span>` : ""}</div>
            <div class="seat-list-meta">
              <span>${s.alive ? "存活" : s.ghost_vote_used ? "死亡·无票" : "死亡·有幽灵票"}</span>
              <span>· ${s.online ? "在线" : "离线"}</span>
              ${view.on_the_block_seat === s.seat_num ? '<span class="badge evil" style="font-size:10px;">处决台</span>' : ""}
            </div>
          </div>
        </div>`
        )
        .join("")}
    </div>`;
  }

  // Nomination history box in Town Square
  const sqHist = document.getElementById("p-sq-history");
  const hist = view.day_nominations_history || [];
  const nomd = view.nominators_today || [];
  const nomed = view.nominees_today || [];
  if (view.phase === "day" && (hist.length || nomd.length || nomed.length)) {
    sqHist.classList.remove("hidden");
    sqHist.innerHTML = `
      <div class="space-between" style="margin-bottom:6px;">
        <strong style="font-size:13px;">今日提名记录</strong>
        <span class="muted" style="font-size:11px;">已发起：${nomd.map((n) => `${n}号`).join("、") || "无"} · 被提名：${nomed.map((n) => `${n}号`).join("、") || "无"}</span>
      </div>
      <div class="nom-history-list">
        ${hist
          .map(
            (h) => `<div class="nom-history-row">
              <span><strong>${h.nominator}号 → ${h.nominee}号</strong></span>
              <span class="muted">${h.yes_count}/${h.threshold} 票（${h.passed ? "上台" : h.tied ? "平票" : "未过"}）${h.yes_seats?.length ? ` · ${h.yes_seats.map((n) => `${n}号`).join(",")}` : ""}</span>
            </div>`
          )
          .join("")}
      </div>
    `;
  } else {
    sqHist.classList.add("hidden");
  }
}

function renderScriptRef(view) {
  const container = document.getElementById("p-script-list");
  if (!view.script || !view.script.roles) return;
  const specials = [...(view.fabled || []), ...(view.loric || [])];
  const jinxes = view.script.jinxes || [];
  let headerHtml = `<div class="space-between" style="margin-bottom:8px;">
    <span class="muted" style="font-size:12px;">${escapeHtml(view.script.name || "")}</span>
    <a href="${escapeHtml(apiUrl(`/wiki?tab=scripts&script=${encodeURIComponent(view.script.id || "trouble_brewing")}`))}" target="_blank" rel="noopener" class="badge gold" style="text-decoration:none; font-size:11px;">完整规则百科 ↗</a>
  </div>`;
  if (specials.length) {
    headerHtml += `<div class="card-sub stack" style="margin-bottom:8px; gap:6px;">
      <strong style="font-size:13px; color:var(--gold);">本局传奇 / 奇遇角色</strong>
      ${specials
        .map(
          (sp) => `<div style="font-size:12px;"><span class="badge ${sp.team === "loric" ? "loric" : "gold"}" style="font-size:10px; padding:1px 6px;">${escapeHtml(sp.name)}</span> ${escapeHtml(sp.ability)}</div>`
        )
        .join("")}
    </div>`;
  }
  if (jinxes.length) {
    headerHtml += `<div class="card-sub stack" style="margin-bottom:8px; gap:6px; border-color:rgba(245,158,11,0.45);">
      <strong style="font-size:13px; color:var(--warn);">本剧本相克规则（灯神 · ${jinxes.length} 条）</strong>
      ${jinxes
        .map(
          (j) => `<div class="muted" style="font-size:12px;"><strong>${escapeHtml(j.role1_name || j.role1)} + ${escapeHtml(j.role2_name || j.role2)}：</strong>${escapeHtml(j.reason)}</div>`
        )
        .join("")}
    </div>`;
  }
  if (scriptViewMode === "first" || scriptViewMode === "other") {
    const order =
      scriptViewMode === "first"
        ? view.script.first_night_order || []
        : view.script.other_night_order || [];
    const roleMap = new Map(view.script.roles.map((r) => [r.id, r]));
    container.innerHTML = headerHtml + order
      .map((id, idx) => {
        if (id === "__minion_info__") {
          return `<div class="script-card">
            <div class="script-card-icon team-minion"><strong>${idx + 1}</strong></div>
            <div><strong>爪牙相认（7+人局）</strong><div class="muted" style="font-size:12px;">首夜爪牙彼此相认并得知恶魔是谁。</div></div>
          </div>`;
        }
        if (id === "__demon_info__") {
          return `<div class="script-card">
            <div class="script-card-icon team-demon"><strong>${idx + 1}</strong></div>
            <div><strong>恶魔信息（7+人局）</strong><div class="muted" style="font-size:12px;">恶魔得知爪牙座位与 3 个不在场善良身份。</div></div>
          </div>`;
        }
        const r = roleMap.get(id);
        if (!r) return "";
        return `<div class="script-card">
          <div class="script-card-icon team-${r.team}">${roleIcon(r.id, r.team, 22)}</div>
          <div style="flex:1; min-width:0;">
            <div class="row" style="margin-bottom:3px;">
              <span class="badge gold" style="font-size:10px; padding:1px 6px;">${idx + 1}</span>
              <strong style="font-size:15px;">${escapeHtml(r.name)}</strong>
              <span class="badge ${teamBadgeClass(r.team)}" style="font-size:10px; padding:1px 6px;">${teamLabel(r.team)}</span>
            </div>
            <div class="muted" style="font-size:13px;">${escapeHtml(r.ability)}</div>
          </div>
        </div>`;
      })
      .join("");
    return;
  }

  const list = view.script.roles.filter((r) => scriptFilter === "all" || r.team === scriptFilter);
  container.innerHTML = headerHtml + list
    .map(
      (r) => `
    <div class="script-card">
      <div class="script-card-icon team-${r.team}">${roleIcon(r.id, r.team, 22)}</div>
      <div style="flex:1; min-width:0;">
        <div class="row" style="margin-bottom:3px;">
          <strong style="font-size:15px;">${escapeHtml(r.name)}</strong>
          <span class="badge ${teamBadgeClass(r.team)}" style="font-size:10px; padding:1px 6px;">${teamLabel(r.team)}</span>
          ${r.first_night ? '<span class="badge gold" style="font-size:10px; padding:1px 6px;">首夜</span>' : ""}
          ${r.other_night ? '<span class="badge" style="font-size:10px; padding:1px 6px;">他夜</span>' : ""}
          <a href="${escapeHtml(apiUrl(`/wiki?role=${encodeURIComponent(r.id)}`))}" target="_blank" rel="noopener" class="badge" style="margin-left:auto; text-decoration:none; font-size:10px; padding:1px 6px; color:var(--gold);">攻略 ↗</a>
        </div>
        <div class="muted" style="font-size:13px;">${escapeHtml(r.ability)}</div>
      </div>
    </div>`
    )
    .join("");
}

function renderNotes(view) {
  let notes = loadNotes();
  // Auto-migrate notes if seat numbers shifted during setup reorder
  let migrated = false;
  const nameToSeat = new Map(view.seats.map((s) => [s.name, String(s.seat_num)]));
  const nextNotes = { ...notes };
  for (const s of view.seats) {
    const curKey = String(s.seat_num);
    const curNote = notes[curKey];
    if (curNote && curNote.seatName && curNote.seatName !== s.name) {
      const movedTo = nameToSeat.get(curNote.seatName);
      if (movedTo && (!notes[movedTo] || notes[movedTo].seatName !== curNote.seatName)) {
        nextNotes[movedTo] = { ...curNote };
        if (nextNotes[curKey] === curNote) delete nextNotes[curKey];
        migrated = true;
      }
    }
  }
  if (migrated) {
    notes = nextNotes;
    saveNotes(notes);
  }

  const globalEl = document.getElementById("p-notes-global");
  if (globalEl) {
    if (document.activeElement !== globalEl) {
      globalEl.value = notes._global || "";
    }
    if (globalEl.dataset.bound !== "1") {
      globalEl.dataset.bound = "1";
      globalEl.addEventListener("input", () => {
        const all = loadNotes();
        all._global = globalEl.value;
        saveNotes(all);
      });
    }
  }

  const roles = (view.script && view.script.roles) || [];
  const container = document.getElementById("p-notes-list");
  container.innerHTML = view.seats
    .map((s) => {
      const n = notes[s.seat_num] || { side: "unknown", guess: "", text: "" };
      return `
        <div class="card-sub stack" style="gap:8px;" data-note-seat="${s.seat_num}" data-note-name="${escapeHtml(s.name)}">
          <div class="space-between">
            <strong style="display:flex; align-items:center; gap:6px;"><span style="color:var(--gold);">#${s.seat_num}</span> ${escapeHtml(s.name)} <span class="badge ${s.alive ? "ok" : "dead"}" style="font-size:10px; padding:1px 6px;">${s.alive ? "存活" : "已死"}</span></strong>
            <div class="segmented" style="padding:2px;">
              <button type="button" class="seg-btn note-side-btn ${n.side === "unknown" ? "active" : ""}" data-side="unknown" style="padding:4px 8px; font-size:11px;">未知</button>
              <button type="button" class="seg-btn note-side-btn ${n.side === "good" ? "active" : ""}" data-side="good" style="padding:4px 8px; font-size:11px;">善</button>
              <button type="button" class="seg-btn note-side-btn ${n.side === "evil" ? "active" : ""}" data-side="evil" style="padding:4px 8px; font-size:11px;">恶</button>
            </div>
          </div>
          <div class="row-nowrap">
            <select class="note-guess" style="flex:1; padding:7px 8px; font-size:13px;">
              <option value="">猜测角色</option>
              ${roles
                .map(
                  (r) =>
                    `<option value="${escapeHtml(r.name)}" ${n.guess === r.name ? "selected" : ""}>${escapeHtml(r.name)}</option>`
                )
                .join("")}
            </select>
            <input class="note-text" type="text" placeholder="备注" value="${escapeHtml(n.text)}" style="flex:1.4; padding:7px 8px; font-size:13px;" />
          </div>
        </div>`;
    })
    .join("");

  container.querySelectorAll("[data-note-seat]").forEach((row) => {
    const sn = row.dataset.noteSeat;
    const seatName = row.dataset.noteName;
    const persist = (sideOverride = null) => {
      const all = loadNotes();
      const prev = all[sn] || { side: "unknown", guess: "", text: "" };
      all[sn] = {
        seatName,
        side: sideOverride || prev.side,
        guess: row.querySelector(".note-guess").value,
        text: row.querySelector(".note-text").value,
      };
      saveNotes(all);
    };
    row.querySelectorAll(".note-side-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        row.querySelectorAll(".note-side-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        persist(btn.dataset.side);
      });
    });
    row.querySelector(".note-guess").addEventListener("change", () => persist());
    row.querySelector(".note-text").addEventListener("input", () => persist());
  });
}

function render(view) {
  latestView = view;
  saveRecentRoom({ code: view.code, role: "player", scriptName: view.script?.name || "" });

  document.getElementById("p-join-card").classList.add("hidden");
  document.getElementById("p-main").classList.remove("hidden");
  document.getElementById("p-bottom-nav").classList.remove("hidden");

  document.body.classList.toggle("night", view.phase === "night");
  document.getElementById("p-code-chip").textContent = view.code;
  document.getElementById("p-seat-title").textContent = `${view.me.seat_num}号 · ${view.me.name}`;
  document.getElementById("p-rename-btn").classList.remove("hidden");

  const phaseEl = document.getElementById("p-phase");
  phaseEl.textContent = phaseLabel(view.phase, view.day_num, view.night_num);
  phaseEl.className = `phase-chip ${view.phase === "night" ? "is-night" : view.phase === "day" || view.phase === "dawn" ? "is-day" : view.phase === "ended" ? "is-ended" : ""}`;

  // Red dot on Identity tab when urgent action awaits
  const needsNightAct =
    view.phase === "night" &&
    ((view.me.current_choose && !view.me.current_choose.submitted) ||
      (view.me.current_info && !view.me.current_info.acknowledged));
  const needsDayInfo =
    view.phase !== "night" &&
    Boolean(view.me.current_info && !view.me.current_info.acknowledged);
  const needsVote =
    view.settings.vote_mode === "phone" &&
    view.active_nomination &&
    view.active_nomination.open &&
    view.me.my_vote === null;
  document.getElementById("p-home-dot").classList.toggle("hidden", !(needsNightAct || needsDayInfo || needsVote));

  // Alive badge
  const aliveBadge = document.getElementById("p-alive-badge");
  if (view.me.alive) {
    aliveBadge.className = "badge ok";
    aliveBadge.textContent = "存活";
  } else if (view.me.ghost_vote_used) {
    aliveBadge.className = "badge dead";
    aliveBadge.textContent = "死亡 · 幽灵票已用";
  } else {
    aliveBadge.className = "badge warn";
    aliveBadge.textContent = "死亡 · 有幽灵票";
  }

  // Dawn banner
  const dawnEl = document.getElementById("p-dawn-banner");
  if ((view.phase === "day" || view.phase === "dawn") && view.dawn_deaths && view.dawn_deaths.length > 0) {
    dawnEl.classList.remove("hidden");
    dawnEl.innerHTML = `<span>${uiIcon("skull", 15)} 昨晚死亡：${view.dawn_deaths.map((n) => `${n}号`).join("、")}</span>`;
  } else {
    dawnEl.classList.add("hidden");
  }

  // Wax-sealed Role Card
  const roleContent = document.getElementById("p-role-content");
  const roleWikiWrap = document.getElementById("p-role-wiki-wrap");
  const roleWikiLink = document.getElementById("p-role-wiki-link");
  const ar = view.me.assigned_role;
  if (!ar) {
    roleContent.innerHTML = `<div class="muted" style="text-align:center; padding:18px 0;">等待说书人发牌...</div>`;
    if (roleWikiWrap) roleWikiWrap.classList.add("hidden");
  } else {
    roleContent.innerHTML = `
      <div class="player-role-disc team-${ar.team}">
        ${roleIcon(ar.id, ar.team, 42)}
      </div>
      <div style="text-align:center; margin-bottom:8px;">
        <div style="font-size:21px; font-weight:800;">${escapeHtml(ar.name)}</div>
        <div class="row" style="justify-content:center; margin-top:4px; gap:6px;">
          <span class="badge ${teamBadgeClass(ar.team)}">${teamLabel(ar.team)}</span>
          ${view.me.alignment ? `<span class="badge ${view.me.alignment === "evil" ? "evil" : "ok"}">当前阵营：${view.me.alignment === "evil" ? "邪恶" : "善良"}</span>` : ""}
        </div>
      </div>
      <div class="muted" style="text-align:center; font-size:14px; color:var(--text);">${escapeHtml(ar.ability)}</div>
    `;
    if (roleWikiWrap && roleWikiLink) {
      roleWikiLink.href = apiUrl(`/wiki?role=${encodeURIComponent(ar.id)}`);
      roleWikiWrap.classList.remove("hidden");
    }
  }
  bindReveal(document.getElementById("p-role-reveal"));

  // History
  const histList = view.me.info_history || [];
  document.getElementById("p-hist-count").textContent = String(histList.length);
  const histContent = document.getElementById("p-history-content");
  histContent.innerHTML = histList.length
    ? histList
        .map(
          (c) => `
        <div style="padding:6px 0; border-bottom:1px solid var(--border-subtle);">
          <div class="muted" style="font-size:11px;">${escapeHtml(c.round_label)}</div>
          ${c.messages.map((m) => `<div>${escapeHtml(m)}</div>`).join("")}
          ${c.extra && Array.isArray(c.extra.grimoire) ? renderGrimoireTable(c.extra.grimoire) : ""}
        </div>`
        )
        .join("")
    : `<div class="muted" style="text-align:center;">暂无记录</div>`;
  bindReveal(document.getElementById("p-history-reveal"));

  // Daytime / Setup private storyteller hint card
  const dayInfoEl = document.getElementById("p-day-info");
  const curInfo = view.me.current_info;
  if (view.phase !== "night" && curInfo && !curInfo.acknowledged) {
    if (lastInfoCardId !== curInfo.id) {
      lastInfoCardId = curInfo.id;
      vibrateCard();
    }
    dayInfoEl.classList.remove("hidden");
    const extraDayHtml =
      curInfo.extra && Array.isArray(curInfo.extra.grimoire)
        ? renderGrimoireTable(curInfo.extra.grimoire)
        : "";
    dayInfoEl.innerHTML = `
      <div class="space-between" style="margin-bottom:8px;">
        <strong style="font-size:15px;">说书人提示卡</strong>
        <span class="badge gold">${escapeHtml(curInfo.round_label || "提示")}</span>
      </div>
      <div id="p-day-info-reveal" class="reveal-box" style="margin-bottom:10px; min-height:96px;">
        <div class="reveal-content">
          ${curInfo.messages.map((m) => `<div style="margin-bottom:6px;">${escapeHtml(m)}</div>`).join("")}
          ${extraDayHtml}
        </div>
        <div class="reveal-overlay">
          <span>长按查看私密提示</span>
        </div>
      </div>
      <button type="button" id="p-day-ack-info" class="gold" style="width:100%;">我已知晓（存入历史）</button>
    `;
    bindReveal(document.getElementById("p-day-info-reveal"));
    document.getElementById("p-day-ack-info").addEventListener("click", async () => {
      try {
        await socket.sendAction("ack_info", {});
      } catch (err) {
        showToast(err.message);
      }
    });
  } else {
    dayInfoEl.classList.add("hidden");
  }

  // Phone voting card (shown in both Identity & Square tabs)
  const renderVoteCardInto = (el) => {
    if (view.settings.vote_mode === "phone" && view.active_nomination && view.active_nomination.open) {
      const nom = view.active_nomination;
      const canVoteYes = view.me.alive || !view.me.ghost_vote_used;
      const myVote = view.me.my_vote;
      const pct = Math.min(100, Math.round((nom.yes_count / Math.max(1, nom.threshold)) * 100));
      const order = nom.vote_order && nom.vote_order.length ? nom.vote_order : view.seats.map((s) => s.seat_num);
      const yesSet = new Set(nom.yes_seats || []);
      const orderedYes = order.filter((n) => yesSet.has(n));
      const masterSeat = view.me.my_master_seat;
      const masterTip = masterSeat
        ? `<div class="badge ${yesSet.has(masterSeat) ? "ok" : "warn"}" style="margin-top:6px; white-space:normal;">你的主人是 #${masterSeat}（${yesSet.has(masterSeat) ? "主人已赞成，你可投票" : "主人尚未赞成"}）</div>`
        : "";
      const ghostTip = !canVoteYes
        ? `<div class="muted" style="font-size:11px; margin-top:4px; color:var(--warn);">你的幽灵票已用尽，本轮只能选择不投</div>`
        : "";
      el.classList.remove("hidden");
      el.innerHTML = `
        <div class="space-between">
          <strong>${uiIcon("hand", 15)} 投票：${nom.nominator}号 → ${nom.nominee}号</strong>
          <span class="badge gold">${nom.yes_count} / ${nom.threshold}</span>
        </div>
        <div class="progress-bar"><div class="progress-fill" style="width:${pct}%;"></div></div>
        <div class="muted" style="font-size:12px;">已赞成：${orderedYes.length ? orderedYes.map((n) => `${n}号`).join("、") : "暂无"}</div>
        ${masterTip}
        ${ghostTip}
        <div class="row" style="margin-top:8px;">
          <button type="button" class="primary lg js-vote-yes" style="flex:1;" ${!canVoteYes ? "disabled" : ""}>赞成处决${myVote === true ? " ✓" : ""}</button>
          <button type="button" class="secondary lg js-vote-no" style="flex:1;">不投${myVote === false ? " ✓" : ""}</button>
        </div>
      `;
      el.querySelector(".js-vote-yes").addEventListener("click", () =>
        socket.sendAction("cast_vote", { vote: true }).catch((e) => showToast(e.message))
      );
      el.querySelector(".js-vote-no").addEventListener("click", () =>
        socket.sendAction("cast_vote", { vote: false }).catch((e) => showToast(e.message))
      );
    } else {
      el.classList.add("hidden");
    }
  };
  renderVoteCardInto(document.getElementById("p-vote-card"));
  renderVoteCardInto(document.getElementById("p-sq-vote-card"));

  const renderExileCardInto = (el) => {
    const ex = view.active_exile;
    if (ex && ex.open) {
      const yesSet = new Set(ex.yes_seats || []);
      const myExVote = view.me.my_exile_vote;
      el.classList.remove("hidden");
      el.innerHTML = `
        <div class="space-between">
          <strong style="color:#e9d5ff;">流放投票：旅行者 #${ex.target_seat} ${escapeHtml(ex.target_name || "")}</strong>
          <span class="badge traveller">${yesSet.size} / ${ex.threshold}</span>
        </div>
        <div class="muted" style="font-size:11px; margin-top:4px;">死活皆可投 · 不消耗幽灵票 · 不占每日处决</div>
        <div class="row" style="margin-top:8px;">
          <button type="button" class="primary lg js-exile-yes" style="flex:1;">赞成流放${myExVote === true ? " ✓" : ""}</button>
          <button type="button" class="secondary lg js-exile-no" style="flex:1;">不投${myExVote === false ? " ✓" : ""}</button>
        </div>
      `;
      el.querySelector(".js-exile-yes").addEventListener("click", () =>
        socket.sendAction("cast_exile_vote", { vote: true }).catch((e) => showToast(e.message))
      );
      el.querySelector(".js-exile-no").addEventListener("click", () =>
        socket.sendAction("cast_exile_vote", { vote: false }).catch((e) => showToast(e.message))
      );
    } else {
      el.classList.add("hidden");
    }
  };
  renderExileCardInto(document.getElementById("p-exile-card"));
  renderExileCardInto(document.getElementById("p-sq-exile-card"));
  updatePlayerTimer();

  // Endgame reveal
  const endEl = document.getElementById("p-end-reveal");
  if (view.reveal) {
    endEl.classList.remove("hidden");
    endEl.innerHTML = `
      <h3 style="margin:0 0 8px;">终局公开魔典</h3>
      <div class="seat-list">
        ${view.reveal.seats
          .map(
            (rs) => `
          <div class="seat-list-row ${rs.alive ? "" : "is-dead"}">
            <div class="seat-mini-disc team-${rs.team || "townsfolk"}">${roleIcon(rs.role_id, rs.team, 18)}</div>
            <div class="seat-list-info">
              <div class="seat-list-name"><span style="color:var(--gold);">#${rs.seat_num}</span> ${escapeHtml(rs.name)}</div>
              <div class="seat-list-meta">
                <span class="badge ${teamBadgeClass(rs.team)}">${escapeHtml(rs.role_name)}</span>
                ${rs.apparent_role_name ? `<span class="badge warn">以为:${escapeHtml(rs.apparent_role_name)}</span>` : ""}
              </div>
            </div>
          </div>`
          )
          .join("")}
      </div>
    `;
  } else {
    endEl.classList.add("hidden");
  }

  renderNightCards(view);
  renderSquare(view);
  renderScriptRef(view);
  renderNotes(view);
}

function startSocket() {
  if (socket) socket.close();
  requestWakeLock();
  socket = createRoomSocket({
    code,
    role: "player",
    getToken,
    onState: render,
    onStatus: (text, state) => {
      const dot = document.getElementById("p-ws-dot");
      dot.className = `ws-dot ${state}`;
      dot.title = text;
    },
    onAuthError: (msg) => {
      localStorage.removeItem(TOKEN_KEY);
      document.getElementById("p-main").classList.add("hidden");
      document.getElementById("p-bottom-nav").classList.add("hidden");
      document.getElementById("p-rename-btn").classList.add("hidden");
      document.getElementById("p-closed-card").classList.add("hidden");
      document.getElementById("p-join-card").classList.remove("hidden");
      loadPublicMeta();
      showToast(msg);
    },
    onRoomClosed: (reason) => {
      showPlayerRoomClosed(reason);
      showToast(reason);
    },
  });
}

document.getElementById("p-join-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("p-name").value.trim();
  if (!name) return;
  const seatVal = document.getElementById("p-seat-select").value;
  const body = { name };
  if (seatVal) body.seat_num = Number(seatVal);
  try {
    const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(code)}/join`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    localStorage.setItem(TOKEN_KEY, res.player_token);
    startSocket();
  } catch (err) {
    showToast(err.message);
  }
});

if (getToken()) {
  startSocket();
} else {
  document.getElementById("p-join-card").classList.remove("hidden");
  loadPublicMeta();
}
