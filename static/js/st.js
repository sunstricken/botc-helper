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
            `<span class="badge warn" style="margin:2px;">${escapeHtml(rem.label)} <a href="#" class="del-rem" data-seat="${s.seat_num}" data-rem="${rem.id}" style="color:inherit;text-decoration:none;">×</a></span>`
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
          <td><span class="badge ${s.alive ? "ok" : "dead"}">${statusText}</span></td>
          <td>
            <div>${remindersHtml || '<span class="muted">无</span>'}</div>
            <button class="secondary sm add-rem-btn" data-seat="${s.seat_num}" style="margin-top:4px;">+标记</button>
          </td>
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

  tbody.querySelectorAll(".del-rem").forEach((a) => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      act("remove_reminder", {
        seat_num: Number(a.dataset.seat),
        reminder_id: a.dataset.rem,
      });
    });
  });

  tbody.querySelectorAll(".add-rem-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const label = window.prompt("输入提示标记名称（如：中毒、醉酒、被保护）：");
      if (!label) return;
      const single = window.confirm("是否为单回合标记（天亮/入夜提示清理）？");
      act("add_reminder", {
        seat_num: Number(btn.dataset.seat),
        label: label.trim(),
        single_round: single,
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

function renderNightPanel(view) {
  const panel = document.getElementById("st-night-panel");
  if (view.phase === "dawn") {
    const pendingSet = new Set(view.pending_deaths || []);
    panel.innerHTML = `
      <h3 style="margin-top:0;">黎明死亡确认</h3>
      <div class="muted" style="margin-bottom:8px;">勾选今晚最终死亡的玩家（天亮公布后才会同步到玩家端与大屏）：</div>
      ${(view.pending_dawn_notes || []).map((n) => `<div class="badge warn" style="margin:2px 0;">${escapeHtml(n)}</div>`).join("<br/>")}
      <div class="choice-grid" style="margin-top:10px;">
        ${view.seats
          .map(
            (s) => `
          <button type="button" class="choice-btn dawn-kill-btn ${pendingSet.has(s.seat_num) ? "selected" : ""}" data-seat="${s.seat_num}">
            ${s.seat_num}号 ${escapeHtml(s.name)}${s.alive ? "" : "(已死)"}
          </button>`
          )
          .join("")}
      </div>
      <button id="btn-announce-dawn" class="primary" style="width:100%;">天亮并公开死亡名单</button>
    `;
    panel.querySelectorAll(".dawn-kill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sn = Number(btn.dataset.seat);
        const next = new Set(latestView.pending_deaths || []);
        if (next.has(sn)) next.delete(sn);
        else next.add(sn);
        act("set_pending_deaths", { seats: [...next] });
      });
    });
    document.getElementById("btn-announce-dawn").addEventListener("click", () => act("announce_dawn", {}));
    return;
  }

  if (view.phase !== "night") {
    panel.innerHTML = `
      <div class="muted">当前不是夜晚阶段（${phaseLabel(view.phase, view.day_num, view.night_num)}）。</div>
      ${(view.phase === "setup" || view.phase === "day") ? `<button id="n-go-night" class="primary" style="margin-top:10px;">进入夜晚</button>` : ""}
    `;
    const btn = document.getElementById("n-go-night");
    if (btn) btn.addEventListener("click", () => act("start_night", {}));
    return;
  }

  const queue = view.night_queue || [];
  const step = queue[view.night_cursor];
  const stState = view.night_step_state || {};

  const queueHtml = queue
    .map((item, idx) => {
      const isCur = idx === view.night_cursor && !item.done;
      const badge = item.done ? "ok" : isCur ? "warn" : "";
      const mark = item.done ? "✓ " : isCur ? "▶ " : "";
      return `<div class="badge ${badge}" style="margin:2px;">${mark}${escapeHtml(item.label)}</div>`;
    })
    .join(" ");

  if (!step || step.done) {
    panel.innerHTML = `
      <h3 style="margin-top:0;">第 ${view.night_num} 夜 · 队列已完成</h3>
      <div style="margin-bottom:10px;">${queueHtml || '<span class="muted">无唤醒角色</span>'}</div>
      <button id="n-go-dawn" class="primary">进入黎明确认</button>
    `;
    document.getElementById("n-go-dawn").addEventListener("click", () => act("start_dawn", {}));
    return;
  }

  const highlightsHtml = (step.highlights || [])
    .map((h) => `<div class="badge evil" style="margin:4px 4px 4px 0;">${escapeHtml(h.text)}</div>`)
    .join("");

  let actionHtml = "";
  if (step.kind === "minion_info" || step.kind === "demon_info") {
    actionHtml = `
      <div class="row" style="margin-top:10px;">
        <button id="n-send-team" class="primary">一键发送${escapeHtml(step.label)}</button>
        <button id="n-skip" class="secondary">跳过</button>
      </div>
    `;
  } else {
    const actorSeat = view.seats.find((s) => s.seat_num === step.seat_num);
    const playerSubmitted = actorSeat && actorSeat.current_choose && actorSeat.current_choose.submitted;
    const playerChoices = playerSubmitted ? actorSeat.current_choose.choices : stState.choices || [];
    const sug = stState.suggestion;
    const defaultMsg = sug
      ? (!sug.reliable && sug.false_text ? sug.false_text : sug.text)
      : "";

    actionHtml = `
      <div class="row" style="margin-top:10px;">
        <button id="n-push-choose" class="secondary">1. 推送选人卡</button>
        <button id="n-confirm-choice" class="warn">2. 确认目标并计算建议</button>
        <button id="n-skip" class="secondary">跳过此步</button>
      </div>
      <div class="muted" style="margin-top:8px;">
        玩家选择回显：${playerChoices.length > 0 ? playerChoices.map((c) => `${c}号`).join("、") : "等待玩家提交（或直接确认）"}
      </div>
      ${
        sug
          ? `<div style="margin-top:10px; padding:10px; background:var(--surface-2); border-radius:8px;">
              <div class="row" style="margin-bottom:6px;">
                <span class="badge ${sug.reliable ? "ok" : "evil"}">${sug.reliable ? "正常可靠" : "受醉酒/中毒影响，默认预填错误信息"}</span>
                ${(sug.notes || []).map((n) => `<span class="badge warn">${escapeHtml(n)}</span>`).join("")}
              </div>
              <div class="row" style="margin-bottom:6px;">
                ${sug.text ? `<button type="button" id="n-use-true" class="secondary sm">填入真实建议</button>` : ""}
                ${sug.false_text ? `<button type="button" id="n-use-false" class="secondary sm">填入错误建议</button>` : ""}
                ${sug.alt_text ? `<button type="button" id="n-use-alt" class="secondary sm">${escapeHtml(sug.alt_label || "切换误登记")}</button>` : ""}
              </div>
              <textarea id="n-info-text" rows="2">${escapeHtml(defaultMsg)}</textarea>
              <button id="n-send-info" class="primary" style="margin-top:8px; width:100%;">3. 发送夜晚信息</button>
            </div>`
          : `<div style="margin-top:10px;">
              <textarea id="n-info-text" rows="2" placeholder="可选：直接输入自定义夜晚信息，或先点击第2步生成建议"></textarea>
              <button id="n-send-info" class="primary" style="margin-top:8px; width:100%;">直接发送夜晚信息</button>
            </div>`
      }
    `;
  }

  panel.innerHTML = `
    <div class="space-between">
      <h3 style="margin:0;">第 ${view.night_num} 夜进度</h3>
      <button id="n-go-dawn" class="secondary sm">结束夜晚进入黎明</button>
    </div>
    <div style="margin:8px 0;">${queueHtml}</div>
    <div class="card" style="background:var(--surface-2); margin-top:8px;">
      <div style="font-size:17px; font-weight:700;">当前：${escapeHtml(step.label)}</div>
      <div>${highlightsHtml}</div>
      <div class="muted" style="margin-top:4px;">${escapeHtml(step.reminder)}</div>
      ${actionHtml}
    </div>
  `;

  document.getElementById("n-go-dawn").addEventListener("click", () => act("start_dawn", {}));
  const skipBtn = document.getElementById("n-skip");
  if (skipBtn) skipBtn.addEventListener("click", () => act("skip_step", { step_id: step.step_id }));
  const teamBtn = document.getElementById("n-send-team");
  if (teamBtn) teamBtn.addEventListener("click", () => act("send_info", { step_id: step.step_id }));
  const pushBtn = document.getElementById("n-push-choose");
  if (pushBtn) pushBtn.addEventListener("click", () => act("push_choose", { step_id: step.step_id }));
  const confBtn = document.getElementById("n-confirm-choice");
  if (confBtn) confBtn.addEventListener("click", () => act("confirm_choice", { step_id: step.step_id }));

  const infoTextarea = document.getElementById("n-info-text");
  const sug = stState.suggestion;
  if (sug && infoTextarea) {
    const tBtn = document.getElementById("n-use-true");
    if (tBtn) tBtn.addEventListener("click", () => { infoTextarea.value = sug.text || ""; });
    const fBtn = document.getElementById("n-use-false");
    if (fBtn) fBtn.addEventListener("click", () => { infoTextarea.value = sug.false_text || ""; });
    const aBtn = document.getElementById("n-use-alt");
    if (aBtn) aBtn.addEventListener("click", () => { infoTextarea.value = sug.alt_text || ""; });
  }
  const sendBtn = document.getElementById("n-send-info");
  if (sendBtn) {
    sendBtn.addEventListener("click", () => {
      const txt = infoTextarea ? infoTextarea.value.trim() : "";
      act("send_info", { step_id: step.step_id, text: txt });
    });
  }
}

let offlineVoteYes = new Set();

function renderDayPanel(view) {
  const panel = document.getElementById("st-day-panel");
  if (view.phase === "ended") {
    panel.innerHTML = `
      <h3 style="margin-top:0;">游戏已结束</h3>
      <div class="badge ${view.winner === "good" ? "good" : "evil"}">${view.winner === "good" ? "善良阵营获胜" : "邪恶阵营获胜"}</div>
      <div style="margin-top:8px;">${escapeHtml(view.win_reason)}</div>
    `;
    return;
  }

  if (view.phase !== "day") {
    panel.innerHTML = `<div class="muted">当前不是白天阶段（${phaseLabel(view.phase, view.day_num, view.night_num)}）。请先进入白天。</div>`;
    return;
  }

  const seatOpts = view.seats
    .map((s) => `<option value="${s.seat_num}">${s.seat_num}号 ${escapeHtml(s.name)}${s.alive ? "" : "(死)"}</option>`)
    .join("");

  const nom = view.active_nomination;
  let voteHtml = "";
  if (nom && !nom.closed) {
    if (view.settings.vote_mode === "offline") {
      voteHtml = `
        <div class="card" style="background:var(--surface-2); margin-top:10px;">
          <div><strong>线下举手记票：</strong>${nom.nominator}号 提名 ${nom.nominee}号（过半需 ${nom.threshold} 票）</div>
          <div class="choice-grid">
            ${view.seats
              .map((s) => {
                const disabled = !s.alive && s.ghost_vote_used;
                return `<button type="button" class="choice-btn off-vote-btn ${offlineVoteYes.has(s.seat_num) ? "selected" : ""}" data-seat="${s.seat_num}" ${disabled ? "disabled" : ""}>
                  ${s.seat_num}号 ${escapeHtml(s.name)}${s.alive ? "" : disabled ? "(无票)" : "(幽灵票)"}
                </button>`;
              })
              .join("")}
          </div>
          <button id="d-record-vote" class="primary" style="width:100%;">确认本轮票数（${offlineVoteYes.size} 票）</button>
        </div>
      `;
    } else {
      voteHtml = `
        <div class="card" style="background:var(--surface-2); margin-top:10px;">
          <div><strong>手机投票中：</strong>${nom.nominator}号 提名 ${nom.nominee}号（过半需 ${nom.threshold} 票）</div>
          <div class="muted" style="margin:6px 0;">已投 ${nom.voted_seats.length} 人 · 当前赞成：${nom.yes_seats.map((n) => `${n}号`).join("、") || "暂无"}</div>
          <div class="row">
            ${!nom.open ? `<button id="d-open-vote" class="primary">开启手机投票</button>` : ""}
            <button id="d-close-vote" class="warn">结束投票并计票</button>
          </div>
        </div>
      `;
    }
  }

  panel.innerHTML = `
    <div class="space-between">
      <h3 style="margin:0;">第 ${view.day_num} 天 · 白天流程</h3>
      <button id="d-go-night" class="secondary sm">结束白天进入夜晚</button>
    </div>

    <div class="card" style="background:var(--surface-2); margin-top:10px;">
      <strong>当前处决台：</strong>
      ${view.on_the_block_seat ? `<span class="badge evil">${view.on_the_block_seat}号（${view.on_the_block_votes} 票）</span>` : `<span class="muted">暂无</span>`}
      ${view.executed_today_seat ? `<span class="badge dead" style="margin-left:8px;">今日已处决：${view.executed_today_seat}号</span>` : ""}
      <div class="row" style="margin-top:8px;">
        <select id="d-exec-seat" style="width:auto; flex:1;">
          ${view.seats.map((s) => `<option value="${s.seat_num}" ${view.on_the_block_seat === s.seat_num ? "selected" : ""}>${s.seat_num}号 ${escapeHtml(s.name)}</option>`).join("")}
        </select>
        <button id="d-execute" class="primary">执行处决</button>
      </div>
    </div>

    <div class="card" style="background:var(--surface-2);">
      <strong>发起提名</strong>
      <div class="row" style="margin-top:6px;">
        <select id="d-nominator" style="flex:1;">${seatOpts}</select>
        <span>提名</span>
        <select id="d-nominee" style="flex:1;">${seatOpts}</select>
        <button id="d-nominate" class="warn">提名</button>
      </div>
      ${voteHtml}
    </div>

    <div class="card" style="background:var(--surface-2);">
      <strong>猎手开枪 / 死亡调整</strong>
      <div class="row" style="margin-top:6px;">
        <select id="d-slayer-shooter" style="flex:1;">${seatOpts}</select>
        <span>射向</span>
        <select id="d-slayer-target" style="flex:1;">${seatOpts}</select>
        <button id="d-slayer-btn" class="secondary">记录猎手开枪</button>
      </div>
      <div class="row" style="margin-top:8px;">
        <select id="d-kill-seat" style="flex:1;">${seatOpts}</select>
        <button id="d-kill-btn" class="secondary sm">非处决击杀</button>
        <button id="d-revive-btn" class="secondary sm">恢复存活</button>
      </div>
    </div>

    <div class="row" style="margin-top:8px;">
      <button id="d-win-good" class="ok">宣布善良阵营获胜</button>
      <button id="d-win-evil" class="primary">宣布邪恶阵营获胜</button>
    </div>
  `;

  document.getElementById("d-go-night").addEventListener("click", () => {
    act("start_night", {});
    switchTab("night");
  });
  document.getElementById("d-nominate").addEventListener("click", () => {
    offlineVoteYes = new Set();
    act("nominate", {
      nominator: Number(document.getElementById("d-nominator").value),
      nominee: Number(document.getElementById("d-nominee").value),
    });
  });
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
  document.getElementById("d-win-good").addEventListener("click", () => {
    act("end_game", { winner: "good", reason: "说书人宣布善良阵营获胜" });
  });
  document.getElementById("d-win-evil").addEventListener("click", () => {
    act("end_game", { winner: "evil", reason: "说书人宣布邪恶阵营获胜" });
  });

  panel.querySelectorAll(".off-vote-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sn = Number(btn.dataset.seat);
      if (offlineVoteYes.has(sn)) offlineVoteYes.delete(sn);
      else offlineVoteYes.add(sn);
      renderDayPanel(latestView);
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
}

function renderAlerts(view) {
  const alertsEl = document.getElementById("st-alerts");
  const blocks = [];
  const sr = view.single_round_reminders || [];
  if (sr.length > 0 && (view.phase === "night" || view.phase === "dawn" || view.phase === "day")) {
    blocks.push(`
      <div class="space-between">
        <div><strong>单回合标记提醒：</strong>${sr.map((r) => `${r.seat_num}号「${escapeHtml(r.label)}」`).join("、")}</div>
        <button id="btn-clear-sr" class="warn sm">一键清理全部单回合标记</button>
      </div>
    `);
  }
  if (view.day_alerts && view.day_alerts.length > 0) {
    for (const da of view.day_alerts) {
      blocks.push(`<div style="margin-top:4px;"><span class="badge warn">白天提示</span> ${escapeHtml(da)}</div>`);
    }
  }
  if (view.win_suggestion && view.phase !== "ended") {
    blocks.push(`
      <div class="space-between" style="margin-top:6px;">
        <div><strong>胜负提示：</strong>${escapeHtml(view.win_suggestion.reason)}</div>
        <button id="btn-accept-win" class="primary sm">确认结束游戏</button>
      </div>
    `);
  }
  if (blocks.length > 0) {
    alertsEl.classList.remove("hidden");
    alertsEl.innerHTML = blocks.join("");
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
  } else {
    alertsEl.classList.add("hidden");
  }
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

  renderAlerts(view);
  renderBluffsAndRH(view);
  renderSeats(view);
  renderNightPanel(view);
  renderDayPanel(view);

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
document.getElementById("btn-start-night").addEventListener("click", () => {
  act("start_night", {});
  switchTab("night");
});
document.getElementById("btn-start-dawn").addEventListener("click", () => {
  act("start_dawn", {});
  switchTab("night");
});
document.getElementById("btn-add-seat").addEventListener("click", () => act("add_seat", {}));
document.getElementById("st-reveal-toggle").addEventListener("change", (e) => {
  act("update_settings", { reveal_on_end: e.target.checked });
});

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
