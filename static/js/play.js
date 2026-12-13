import {
  apiFetch,
  bindReveal,
  createRoomSocket,
  escapeHtml,
  phaseLabel,
  requestWakeLock,
  showToast,
  teamBadgeClass,
  teamLabel,
  vibrateCard,
} from "./common.js";

const code = window.BOTC.code;
const TOKEN_KEY = `botc.player.${code}`;
const NOTES_KEY = `botc.notes.${code}`;

let socket = null;
let latestView = null;
let selectedTargets = [];
let lastChooseStepId = null;
let lastInfoCardId = null;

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
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === name);
  });
  ["home", "script", "notes"].forEach((t) => {
    document.getElementById(`tab-${t}`).classList.toggle("hidden", t !== name);
  });
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

function renderScriptRef(view) {
  const container = document.getElementById("p-script-list");
  if (!view.script || !view.script.roles) return;
  const groups = { townsfolk: [], outsider: [], minion: [], demon: [] };
  for (const r of view.script.roles) {
    if (groups[r.team]) groups[r.team].push(r);
  }
  container.innerHTML = Object.entries(groups)
    .filter(([, list]) => list.length > 0)
    .map(
      ([team, list]) => `
      <div style="margin-bottom:12px;">
        <div style="margin-bottom:6px;"><span class="badge ${teamBadgeClass(team)}">${teamLabel(team)}</span></div>
        ${list
          .map(
            (r) => `
          <div style="padding:8px 0; border-bottom:1px solid var(--border);">
            <div style="font-weight:700;">${escapeHtml(r.name)}</div>
            <div class="muted">${escapeHtml(r.ability)}</div>
          </div>`
          )
          .join("")}
      </div>`
    )
    .join("");
}

function renderNotes(view) {
  const notes = loadNotes();
  const container = document.getElementById("p-notes-list");
  container.innerHTML = view.seats
    .map((s) => {
      const n = notes[s.seat_num] || { side: "unknown", guess: "", text: "" };
      return `
        <div style="padding:10px 0; border-bottom:1px solid var(--border);" data-note-seat="${s.seat_num}">
          <div class="space-between" style="margin-bottom:6px;">
            <strong>${s.seat_num}号 · ${escapeHtml(s.name)}</strong>
            <select class="note-side" style="width:auto; padding:4px 8px; font-size:13px;">
              <option value="unknown" ${n.side === "unknown" ? "selected" : ""}>未知</option>
              <option value="good" ${n.side === "good" ? "selected" : ""}>疑似善良</option>
              <option value="evil" ${n.side === "evil" ? "selected" : ""}>疑似邪恶</option>
            </select>
          </div>
          <div class="row">
            <input class="note-guess" type="text" placeholder="猜测角色" value="${escapeHtml(n.guess)}" style="flex:1; padding:6px 8px; font-size:13px;" />
            <input class="note-text" type="text" placeholder="备注" value="${escapeHtml(n.text)}" style="flex:2; padding:6px 8px; font-size:13px;" />
          </div>
        </div>
      `;
    })
    .join("");

  container.querySelectorAll("[data-note-seat]").forEach((row) => {
    const sn = row.dataset.noteSeat;
    const persist = () => {
      const all = loadNotes();
      all[sn] = {
        side: row.querySelector(".note-side").value,
        guess: row.querySelector(".note-guess").value,
        text: row.querySelector(".note-text").value,
      };
      saveNotes(all);
    };
    row.querySelector(".note-side").addEventListener("change", persist);
    row.querySelector(".note-guess").addEventListener("input", persist);
    row.querySelector(".note-text").addEventListener("input", persist);
  });
}

function renderNightCards(view) {
  const me = view.me;
  const isNight = view.phase === "night";
  const waitEl = document.getElementById("p-night-wait");
  const chooseEl = document.getElementById("p-night-choose");
  const infoEl = document.getElementById("p-night-info");

  const choose = isNight ? me.current_choose : null;
  const info = isNight ? me.current_info : null;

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
      <div style="font-weight:700; margin-bottom:6px;">夜晚行动</div>
      <div style="margin-bottom:8px;">${escapeHtml(choose.text)}（需选择 ${choose.count} 人）</div>
      <div class="choice-grid">
        ${validSeats
          .map(
            (s) => `
          <button type="button" class="choice-btn ${selectedTargets.includes(s.seat_num) ? "selected" : ""}" data-pick="${s.seat_num}">
            ${s.seat_num}号 ${escapeHtml(s.name)}${s.alive ? "" : "(死)"}
          </button>`
          )
          .join("")}
      </div>
      <button id="p-submit-choose" class="primary" style="width:100%;" ${selectedTargets.length === choose.count ? "" : "disabled"}>确认选择</button>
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
        <div style="margin-top:8px; max-height:220px; overflow:auto; font-size:12px;">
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
      <div style="font-weight:700; margin-bottom:6px;">今晚信息（长按下方区域查看）</div>
      <div id="p-info-reveal" class="reveal-box" style="margin-bottom:10px;">
        <div class="reveal-content">
          ${info.messages.map((m) => `<div style="margin-bottom:4px;">${escapeHtml(m)}</div>`).join("")}
          ${extraHtml}
        </div>
        <div class="reveal-overlay">长按此处查看今晚信息</div>
      </div>
      <button id="p-ack-info" class="primary" style="width:100%;">我已知晓</button>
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

  const showWait = isNight && !(choose && !choose.submitted) && !(info && !info.acknowledged);
  waitEl.classList.toggle("hidden", !showWait);
}

function render(view) {
  latestView = view;
  document.getElementById("p-join-card").classList.add("hidden");
  document.getElementById("p-main").classList.remove("hidden");

  document.body.classList.toggle("night", view.phase === "night");
  document.getElementById("p-code").textContent = view.code;
  document.getElementById("p-seat-title").textContent = `${view.me.seat_num}号 · ${view.me.name}`;
  document.getElementById("p-phase").textContent = phaseLabel(view.phase, view.day_num, view.night_num);

  const aliveBadge = document.getElementById("p-alive-badge");
  if (view.me.alive) {
    aliveBadge.className = "badge ok";
    aliveBadge.textContent = "存活";
  } else if (view.me.ghost_vote_used) {
    aliveBadge.className = "badge dead";
    aliveBadge.textContent = "死亡（幽灵票已用）";
  } else {
    aliveBadge.className = "badge warn";
    aliveBadge.textContent = "死亡（有幽灵票）";
  }

  const roleContent = document.getElementById("p-role-content");
  const ar = view.me.assigned_role;
  if (!ar) {
    roleContent.innerHTML = `<div class="muted">等待说书人发牌...</div>`;
  } else {
    roleContent.innerHTML = `
      <div class="row" style="margin-bottom:6px;">
        <span style="font-size:20px; font-weight:800;">${escapeHtml(ar.name)}</span>
        <span class="badge ${teamBadgeClass(ar.team)}">${teamLabel(ar.team)}</span>
      </div>
      <div>${escapeHtml(ar.ability)}</div>
    `;
  }
  bindReveal(document.getElementById("p-role-reveal"));

  const histContent = document.getElementById("p-history-content");
  if (view.me.info_history && view.me.info_history.length > 0) {
    histContent.innerHTML = view.me.info_history
      .map(
        (c) => `
        <div style="padding:6px 0; border-bottom:1px solid var(--border);">
          <div class="muted">${escapeHtml(c.round_label)}</div>
          ${c.messages.map((m) => `<div>${escapeHtml(m)}</div>`).join("")}
        </div>`
      )
      .join("");
  } else {
    histContent.innerHTML = `<div class="muted">暂无记录</div>`;
  }
  bindReveal(document.getElementById("p-history-reveal"));

  renderNightCards(view);

  const voteEl = document.getElementById("p-vote-card");
  if (view.settings.vote_mode === "phone" && view.active_nomination && view.active_nomination.open) {
    const nom = view.active_nomination;
    const canVoteYes = view.me.alive || !view.me.ghost_vote_used;
    const myVote = view.me.my_vote;
    voteEl.classList.remove("hidden");
    voteEl.innerHTML = `
      <div style="font-weight:700; margin-bottom:6px;">手机投票中：${nom.nominator}号 提名 ${nom.nominee}号</div>
      <div class="muted" style="margin-bottom:8px;">当前票数：${nom.yes_count} / 过半需 ${nom.threshold} 票</div>
      <div class="row">
        <button id="p-vote-yes" class="primary" style="flex:1;" ${!canVoteYes ? "disabled" : ""}>赞成处决${myVote === true ? "（已选）" : ""}</button>
        <button id="p-vote-no" class="secondary" style="flex:1;">不投${myVote === false ? "（已选）" : ""}</button>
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

  document.getElementById("p-seats-list").innerHTML = view.seats
    .map(
      (s) => `
      <div class="seat-tile ${s.alive ? "" : "dead"} ${view.on_the_block_seat === s.seat_num ? "on-block" : ""}">
        <div class="muted">#${s.seat_num}</div>
        <div style="font-weight:700;">${escapeHtml(s.name)}</div>
        <div class="muted" style="font-size:11px;">${s.alive ? "存活" : s.ghost_vote_used ? "亡·无票" : "亡·有票"} · ${s.online ? "在线" : "离线"}</div>
      </div>`
    )
    .join("");

  const endEl = document.getElementById("p-end-reveal");
  if (view.reveal) {
    endEl.classList.remove("hidden");
    endEl.innerHTML = `
      <h3 style="margin-top:0;">终局公开魔典</h3>
      ${view.reveal.seats
        .map(
          (rs) => `<div>${rs.seat_num}号 ${escapeHtml(rs.name)}：<strong>${escapeHtml(rs.role_name)}</strong>${rs.apparent_role_name ? `（以为:${escapeHtml(rs.apparent_role_name)}）` : ""}</div>`
        )
        .join("")}
    `;
  } else {
    endEl.classList.add("hidden");
  }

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
    onStatus: (text) => {
      document.getElementById("p-ws").textContent = text;
    },
    onAuthError: (msg) => {
      localStorage.removeItem(TOKEN_KEY);
      document.getElementById("p-main").classList.add("hidden");
      document.getElementById("p-join-card").classList.remove("hidden");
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
}
