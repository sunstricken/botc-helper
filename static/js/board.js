import { renderTownSquareRing } from "./circle.js";
import {
  apiUrl,
  bindSheetClose,
  copyText,
  createRoomSocket,
  escapeHtml,
  phaseLabel,
  removeRecentRoom,
  saveRecentRoom,
  teamBadgeClass,
  teamLabel,
} from "./common.js";
import { roleIcon, uiIcon } from "./icons.js";

const code = window.BOTC.code;
let latestView = null;
let qrManualState = null; // null = auto (show in lobby, hide once started)
let bTimerHandle = null;

function updateBoardTimer() {
  const el = document.getElementById("b-timer-bar");
  if (!el || !latestView || !latestView.timer_ends_at) {
    if (el) el.classList.add("hidden");
    return;
  }
  const diff = Math.max(0, Math.ceil(latestView.timer_ends_at - Date.now() / 1000));
  const m = String(Math.floor(diff / 60)).padStart(2, "0");
  const s = String(diff % 60).padStart(2, "0");
  el.classList.remove("hidden");
  el.innerHTML = `${uiIcon("clock", 16)} ${escapeHtml(latestView.timer_label || "讨论倒计时")} · ${diff > 0 ? `${m}:${s}` : "时间到！"}`;
}
bTimerHandle = setInterval(updateBoardTimer, 1000);

document.getElementById("b-qr-toggle").innerHTML = uiIcon("qr", 18);
document.getElementById("b-reveal-close").innerHTML = uiIcon("close", 18);
document.getElementById("b-qr-img").src = apiUrl(
  `/api/v1/rooms/${encodeURIComponent(code)}/qr?target=play`
);

document.getElementById("b-code-chip").addEventListener("click", () => {
  copyText(code, `已复制房间码 ${code}`);
});

const revealSheet = document.getElementById("b-reveal-sheet");
bindSheetClose(revealSheet, () => revealSheet.classList.add("hidden"));
document.getElementById("b-reveal-close").addEventListener("click", () => {
  revealSheet.classList.add("hidden");
});
document.getElementById("b-reveal-btn").addEventListener("click", () => {
  revealSheet.classList.remove("hidden");
});

document.getElementById("b-qr-toggle").addEventListener("click", () => {
  const floatEl = document.getElementById("b-qr-float");
  const isHidden = floatEl.classList.contains("hidden");
  qrManualState = isHidden;
  updateQrVisibility();
});

function updateQrVisibility() {
  if (!latestView) return;
  const floatEl = document.getElementById("b-qr-float");
  const btn = document.getElementById("b-qr-toggle");
  const show = qrManualState !== null ? qrManualState : latestView.phase === "lobby";
  floatEl.classList.toggle("hidden", !show);
  btn.classList.toggle("active", show);
}

function renderCenter(view) {
  const aliveCount = view.seats.filter((s) => s.alive).length;
  const threshold = Math.max(1, Math.ceil(aliveCount / 2));

  if (view.phase === "ended" && view.winner) {
    return `
      <div style="color:var(--gold);">${uiIcon("crown", 32)}</div>
      <div class="circle-center-title">${view.winner === "good" ? "善良阵营获胜" : "邪恶阵营获胜"}</div>
      <div class="circle-center-sub">${escapeHtml(view.win_reason || "")}</div>
    `;
  }

  if (view.phase === "night") {
    return `
      <div style="color:#a5b4fc;">${uiIcon("moon", 32)}</div>
      <div class="circle-center-title">第 ${view.night_num} 夜</div>
      <div class="circle-center-sub">请闭眼 · 存活 ${aliveCount} / ${view.seats.length}</div>
    `;
  }

  const lines = [];
  if (view.dawn_deaths && view.dawn_deaths.length > 0 && (view.phase === "day" || view.phase === "dawn")) {
    lines.push(`昨晚死亡：${view.dawn_deaths.map((n) => `${n}号`).join("、")}`);
  } else if (view.phase === "day") {
    lines.push("昨晚是平安夜");
  }
  if (view.active_exile && view.active_exile.open) {
    const ex = view.active_exile;
    lines.push(`流放投票：#${ex.target_seat}（${(ex.yes_seats || []).length}/${ex.threshold}）`);
  }
  if (view.active_nomination && !view.active_nomination.closed) {
    const nom = view.active_nomination;
    if (nom.open) {
      lines.push(`投票中：${nom.nominator}→${nom.nominee}（${nom.yes_count}/${nom.threshold}）`);
    } else {
      lines.push(`正在提名：${nom.nominator}→${nom.nominee}（线下举手 · 需 ${nom.threshold} 票）`);
    }
  } else if (view.on_the_block_seat) {
    lines.push(`处决台：${view.on_the_block_seat}号（${view.on_the_block_votes} 票）`);
  }
  if (view.executed_today_seat) {
    lines.push(`今日处决：${view.executed_today_seat}号`);
  }

  return `
    <div style="color:var(--gold);">${view.phase === "day" || view.phase === "dawn" ? uiIcon("sun", 28) : uiIcon("clocktower", 30)}</div>
    <div class="circle-center-title">${escapeHtml(phaseLabel(view.phase, view.day_num, view.night_num))}</div>
    <div class="board-clock-stats">
      <div><strong>${aliveCount}</strong>存活</div>
      <div><strong>${threshold}</strong>过半票</div>
    </div>
    ${lines.length ? `<div class="circle-center-sub" style="color:#fde68a;">${lines.map(escapeHtml).join("<br/>")}</div>` : ""}
  `;
}

function renderRevealSheet(view) {
  const btn = document.getElementById("b-reveal-btn");
  if (!view.reveal) {
    btn.classList.add("hidden");
    revealSheet.classList.add("hidden");
    return;
  }
  btn.classList.remove("hidden");
  document.getElementById("b-reveal-body").innerHTML = `
    <div class="badge ${view.winner === "good" ? "good" : "evil"}" style="margin-bottom:10px;">
      ${view.winner === "good" ? "善良阵营获胜" : "邪恶阵营获胜"} · ${escapeHtml(view.win_reason || "")}
    </div>
    <div class="seat-list">
      ${view.reveal.seats
        .map(
          (rs) => `
        <div class="seat-list-row ${rs.alive ? "" : "is-dead"}">
          <div class="seat-mini-disc team-${rs.team || "townsfolk"}">${roleIcon(rs.role_id, rs.team, 20)}</div>
          <div class="seat-list-info">
            <div class="seat-list-name"><span style="color:var(--gold);">#${rs.seat_num}</span> ${escapeHtml(rs.name)}</div>
            <div class="seat-list-meta">
              <span class="badge ${teamBadgeClass(rs.team)}">${escapeHtml(rs.role_name)}</span>
              ${rs.apparent_role_name ? `<span class="badge warn">以为:${escapeHtml(rs.apparent_role_name)}</span>` : ""}
              <span>${rs.alive ? "存活" : "死亡"}</span>
            </div>
          </div>
        </div>`
        )
        .join("")}
    </div>
  `;
}

function render(view) {
  latestView = view;
  saveRecentRoom({ code: view.code, role: "board", scriptName: view.script?.name || "" });

  document.body.classList.toggle("theme-night", view.phase === "night");
  document.body.classList.toggle("theme-day", view.phase === "day" || view.phase === "dawn");

  document.getElementById("b-code-chip").textContent = view.code;
  document.getElementById("b-qr-code").textContent = view.code;
  document.getElementById("b-script").textContent = `${view.script?.name || ""}`;
  const specials = [...(view.fabled || []), ...(view.loric || [])];
  const spText = specials.length ? ` · ${specials.map((x) => x.name).join("/")}` : "";
  document.getElementById("b-sub").textContent = view.reveal
    ? `${view.seats.length} 人 · 终局公开魔典${spText}`
    : `${view.seats.length} 人 · 公共广场${spText}`;

  const phaseEl = document.getElementById("b-phase");
  phaseEl.textContent = phaseLabel(view.phase, view.day_num, view.night_num);
  phaseEl.className = `phase-chip ${view.phase === "night" ? "is-night" : view.phase === "day" || view.phase === "dawn" ? "is-day" : view.phase === "ended" ? "is-ended" : ""}`;

  updateQrVisibility();

  const revealMap = new Map();
  if (view.reveal && view.reveal.seats) {
    for (const rs of view.reveal.seats) revealMap.set(rs.seat_num, rs);
  }
  const yesSet = new Set(
    view.active_nomination && view.active_nomination.open
      ? view.active_nomination.yes_seats || []
      : []
  );

  renderTownSquareRing({
    container: document.getElementById("b-ring"),
    seats: view.seats,
    centerHtml: renderCenter(view),
    renderToken: (s) => {
      const rs = revealMap.get(s.seat_num);
      const teamCls = rs ? `team-${rs.team}` : s.is_traveller ? "team-traveller" : "team-public";
      const deadCls = s.alive ? "" : "is-dead";
      const blockCls =
        view.on_the_block_seat === s.seat_num ||
        (view.active_nomination && !view.active_nomination.closed && view.active_nomination.nominee === s.seat_num)
          ? "is-on-block"
          : "";
      const voteCls = yesSet.has(s.seat_num) ? "is-vote-yes" : "";
      const innerIcon = rs
        ? roleIcon(rs.role_id, rs.team, 24)
        : s.is_traveller
        ? roleIcon(s.traveller_role_id, "traveller", 22)
        : `<span class="token-seat-num" style="font-size:18px;">${s.seat_num}</span>`;
      const roleTag = rs
        ? `<span class="token-role-name">${escapeHtml(rs.role_name)}</span>`
        : s.is_traveller && s.traveller_role_name
        ? `<span class="token-role-name" style="color:#e9d5ff;">${escapeHtml(s.traveller_role_name)}</span>`
        : "";
      const shroud = s.alive ? "" : `<div class="token-shroud">${uiIcon("shroud", 22)}</div>`;
      const ghost = s.alive
        ? ""
        : `<div class="token-ghost ${s.ghost_vote_used ? "used" : ""}" title="${s.ghost_vote_used ? "幽灵票已用" : "有幽灵票"}">${uiIcon("ghost", 10)}</div>`;
      const hand = yesSet.has(s.seat_num) ? `<div class="token-vote-hand">${uiIcon("hand", 13)}</div>` : "";
      const dotCls = s.online ? "" : "offline";

      return `
        <div class="token-wrap">
          ${shroud}
          ${hand}
          <div class="token-disc ${teamCls} ${deadCls} ${blockCls} ${voteCls}">
            ${innerIcon}
            ${roleTag}
            ${ghost}
            <span class="token-online-dot ${dotCls}"></span>
          </div>
          <div class="token-seat-plate"><span class="num">${s.seat_num}</span>${escapeHtml(s.name)}</div>
        </div>
      `;
    },
  });

  renderRevealSheet(view);
  updateBoardTimer();

  const histBox = document.getElementById("b-nom-history");
  const hist = view.day_nominations_history || [];
  if (view.phase === "day" && hist.length > 0) {
    histBox.classList.remove("hidden");
    histBox.innerHTML = `
      <div class="row" style="gap:8px; justify-content:center; flex-wrap:wrap;">
        <strong style="font-size:12px; color:var(--gold);">今日提名：</strong>
        ${hist
          .map(
            (h) => `<span class="badge ${h.passed ? "evil" : ""}">${h.nominator}→${h.nominee}（${h.yes_count}/${h.threshold}${h.passed ? "·上台" : h.tied ? "·平票" : ""}）</span>`
          )
          .join("")}
      </div>
    `;
  } else {
    histBox.classList.add("hidden");
  }
}

function showBoardRoomClosed(reason) {
  removeRecentRoom(code);
  document.getElementById("b-ring").classList.add("hidden");
  document.getElementById("b-timer-bar").classList.add("hidden");
  document.getElementById("b-nom-history").classList.add("hidden");
  document.getElementById("b-qr-float").classList.add("hidden");
  document.getElementById("b-reveal-btn").classList.add("hidden");
  const reasonEl = document.getElementById("b-closed-reason");
  if (reasonEl) reasonEl.textContent = reason || "该房间已被解散或因长时间闲置自动销毁。";
  document.getElementById("b-closed-card").classList.remove("hidden");
  document.getElementById("b-ws").textContent = "已解散";
  document.getElementById("b-ws-dot").className = "ws-dot offline";
}

createRoomSocket({
  code,
  role: "board",
  getToken: () => null,
  onState: render,
  onStatus: (text, state) => {
    document.getElementById("b-ws").textContent = text;
    document.getElementById("b-ws-dot").className = `ws-dot ${state}`;
  },
  onAuthError: (msg) => {
    document.getElementById("b-ws").textContent = msg;
    document.getElementById("b-ws-dot").className = "ws-dot offline";
  },
  onRoomClosed: (reason) => {
    showBoardRoomClosed(reason);
  },
});
