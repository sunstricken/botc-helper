import { renderTownSquareRing } from "./circle.js";
import {
  apiFetch,
  bindReveal,
  createRoomSocket,
  escapeHtml,
  phaseLabel,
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
let scriptFilter = "all";
let selectedTargets = [];
let lastChooseStepId = null;
let lastInfoCardId = null;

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

document.querySelectorAll("#p-script-filter .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    scriptFilter = btn.dataset.team;
    document.querySelectorAll("#p-script-filter .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.team === scriptFilter);
    });
    if (latestView) renderScriptRef(latestView);
  });
});

async function loadPublicMeta() {
  try {
    const pub = await apiFetch(`/api/v1/rooms/${encodeURIComponent(code)}/public`);
    document.getElementById("p-join-meta").textContent =
      `剧本：${pub.script?.name || ""} · 当前已入座 ${pub.seats.length} 人`;
  } catch (err) {
    document.getElementById("p-join-meta").textContent = err.message;
  }
}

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
      extraHtml = `
        <div class="table-wrap" style="margin-top:8px; max-height:220px; overflow:auto;">
          <table>
            <thead><tr><th>号</th><th>玩家</th><th>角色</th><th>标记</th></tr></thead>
            <tbody>
              ${info.extra.grimoire
                .map(
                  (g) => `
                <tr>
                  <td>${g.seat_num}</td>
                  <td>${escapeHtml(g.name)}</td>
                  <td>${escapeHtml(g.role_name)}</td>
                  <td>${escapeHtml((g.reminders || []).join(","))}</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>`;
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
        return `
          <div class="token-wrap">
            ${shroud}
            <div class="token-disc team-public ${deadCls} ${blockCls} ${selCls}">
              <span class="token-seat-num" style="font-size:15px;">${s.seat_num}</span>
              ${isMe ? `<span class="token-role-name" style="color:#86efac;">我</span>` : ""}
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
            <div class="seat-list-name">${escapeHtml(s.name)} ${s.seat_num === view.me.seat_num ? '<span class="badge ok" style="font-size:10px;">我</span>' : ""}</div>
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
}

function renderScriptRef(view) {
  const container = document.getElementById("p-script-list");
  if (!view.script || !view.script.roles) return;
  const list = view.script.roles.filter((r) => scriptFilter === "all" || r.team === scriptFilter);
  container.innerHTML = list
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
        </div>
        <div class="muted" style="font-size:13px;">${escapeHtml(r.ability)}</div>
      </div>
    </div>`
    )
    .join("");
}

function renderNotes(view) {
  const notes = loadNotes();
  const roles = (view.script && view.script.roles) || [];
  const container = document.getElementById("p-notes-list");
  container.innerHTML = view.seats
    .map((s) => {
      const n = notes[s.seat_num] || { side: "unknown", guess: "", text: "" };
      return `
        <div class="card-sub stack" style="gap:8px;" data-note-seat="${s.seat_num}">
          <div class="space-between">
            <strong><span style="color:var(--gold);">#${s.seat_num}</span> ${escapeHtml(s.name)}</strong>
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
    const persist = (sideOverride = null) => {
      const all = loadNotes();
      const prev = all[sn] || { side: "unknown", guess: "", text: "" };
      all[sn] = {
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

  const phaseEl = document.getElementById("p-phase");
  phaseEl.textContent = phaseLabel(view.phase, view.day_num, view.night_num);
  phaseEl.className = `phase-chip ${view.phase === "night" ? "is-night" : view.phase === "day" || view.phase === "dawn" ? "is-day" : view.phase === "ended" ? "is-ended" : ""}`;

  // Red dot on Identity tab when urgent action awaits
  const needsNightAct =
    view.phase === "night" &&
    ((view.me.current_choose && !view.me.current_choose.submitted) ||
      (view.me.current_info && !view.me.current_info.acknowledged));
  const needsVote =
    view.settings.vote_mode === "phone" &&
    view.active_nomination &&
    view.active_nomination.open &&
    view.me.my_vote === null;
  document.getElementById("p-home-dot").classList.toggle("hidden", !(needsNightAct || needsVote));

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
  const ar = view.me.assigned_role;
  if (!ar) {
    roleContent.innerHTML = `<div class="muted" style="text-align:center; padding:18px 0;">等待说书人发牌...</div>`;
  } else {
    roleContent.innerHTML = `
      <div class="player-role-disc team-${ar.team}">
        ${roleIcon(ar.id, ar.team, 42)}
      </div>
      <div style="text-align:center; margin-bottom:8px;">
        <div style="font-size:21px; font-weight:800;">${escapeHtml(ar.name)}</div>
        <span class="badge ${teamBadgeClass(ar.team)}" style="margin-top:4px;">${teamLabel(ar.team)}</span>
      </div>
      <div class="muted" style="text-align:center; font-size:14px; color:var(--text);">${escapeHtml(ar.ability)}</div>
    `;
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
        </div>`
        )
        .join("")
    : `<div class="muted" style="text-align:center;">暂无记录</div>`;
  bindReveal(document.getElementById("p-history-reveal"));

  // Phone voting card
  const voteEl = document.getElementById("p-vote-card");
  if (view.settings.vote_mode === "phone" && view.active_nomination && view.active_nomination.open) {
    const nom = view.active_nomination;
    const canVoteYes = view.me.alive || !view.me.ghost_vote_used;
    const myVote = view.me.my_vote;
    const pct = Math.min(100, Math.round((nom.yes_count / Math.max(1, nom.threshold)) * 100));
    voteEl.classList.remove("hidden");
    voteEl.innerHTML = `
      <div class="space-between">
        <strong>${uiIcon("hand", 15)} 投票：${nom.nominator}号 → ${nom.nominee}号</strong>
        <span class="badge gold">${nom.yes_count} / ${nom.threshold}</span>
      </div>
      <div class="progress-bar"><div class="progress-fill" style="width:${pct}%;"></div></div>
      <div class="row" style="margin-top:8px;">
        <button type="button" id="p-vote-yes" class="primary lg" style="flex:1;" ${!canVoteYes ? "disabled" : ""}>赞成处决${myVote === true ? " ✓" : ""}</button>
        <button type="button" id="p-vote-no" class="secondary lg" style="flex:1;">不投${myVote === false ? " ✓" : ""}</button>
      </div>
    `;
    document.getElementById("p-vote-yes").addEventListener("click", () =>
      socket.sendAction("cast_vote", { vote: true }).catch((e) => showToast(e.message))
    );
    document.getElementById("p-vote-no").addEventListener("click", () =>
      socket.sendAction("cast_vote", { vote: false }).catch((e) => showToast(e.message))
    );
  } else {
    voteEl.classList.add("hidden");
  }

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
      document.getElementById("p-join-card").classList.remove("hidden");
      loadPublicMeta();
      showToast(msg);
    },
  });
}

document.getElementById("p-join-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("p-name").value.trim();
  if (!name) return;
  try {
    const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(code)}/join`, {
      method: "POST",
      body: JSON.stringify({ name }),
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
