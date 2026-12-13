import {
  createRoomSocket,
  escapeHtml,
  phaseLabel,
  teamBadgeClass,
  teamLabel,
} from "./common.js";

const code = window.BOTC.code;

function render(view) {
  document.getElementById("b-code").textContent = view.code;
  document.getElementById("b-script").textContent = `剧本：${view.script?.name || ""} · 人数：${view.seats.length}`;
  document.getElementById("b-phase").textContent = phaseLabel(view.phase, view.day_num, view.night_num);

  const banner = document.getElementById("b-status-banner");
  const msgs = [];
  if (view.dawn_deaths && view.dawn_deaths.length > 0 && (view.phase === "day" || view.phase === "dawn")) {
    msgs.push(`昨晚死亡：${view.dawn_deaths.map((n) => `${n}号`).join("、")}`);
  }
  if (view.on_the_block_seat) {
    msgs.push(`当前最高票（处决台）：${view.on_the_block_seat}号（${view.on_the_block_votes} 票）`);
  }
  if (view.executed_today_seat) {
    msgs.push(`今日被处决：${view.executed_today_seat}号`);
  }
  if (view.winner) {
    msgs.push(`游戏结束：${view.winner === "good" ? "善良阵营获胜" : "邪恶阵营获胜"}（${view.win_reason}）`);
  }
  if (msgs.length > 0) {
    banner.classList.remove("hidden");
    banner.innerHTML = msgs.map((m) => `<div>${escapeHtml(m)}</div>`).join("");
  } else {
    banner.classList.add("hidden");
  }

  const grid = document.getElementById("b-seats");
  grid.innerHTML = view.seats
    .map((s) => {
      const deadClass = s.alive ? "" : "dead";
      const blockClass = view.on_the_block_seat === s.seat_num ? "on-block" : "";
      const ghostHtml = s.alive
        ? `<span class="badge ok">存活</span>`
        : s.ghost_vote_used
        ? `<span class="badge dead">已用幽灵票</span>`
        : `<span class="badge warn">有幽灵票</span>`;
      return `
        <div class="seat-tile ${deadClass} ${blockClass}">
          <div class="muted">#${s.seat_num}</div>
          <div style="font-weight:700; font-size:16px; margin:4px 0;">${escapeHtml(s.name)}</div>
          <div>${ghostHtml}</div>
          <div class="muted" style="margin-top:4px; font-size:11px;">${s.online ? "在线" : "离线"}</div>
        </div>
      `;
    })
    .join("");

  const revealEl = document.getElementById("b-reveal");
  if (view.reveal) {
    revealEl.classList.remove("hidden");
    revealEl.innerHTML = `
      <h3 style="margin-top:0;">终局揭晓</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>座位</th><th>玩家</th><th>真实角色</th><th>阵营</th><th>状态</th></tr></thead>
          <tbody>
            ${view.reveal.seats
              .map(
                (rs) => `
              <tr>
                <td>${rs.seat_num}号</td>
                <td>${escapeHtml(rs.name)}</td>
                <td>${escapeHtml(rs.role_name)}${rs.apparent_role_name ? ` (以为:${escapeHtml(rs.apparent_role_name)})` : ""}</td>
                <td><span class="badge ${teamBadgeClass(rs.team)}">${teamLabel(rs.team)}</span></td>
                <td>${rs.alive ? "存活" : "死亡"}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  } else {
    revealEl.classList.add("hidden");
  }
}

createRoomSocket({
  code,
  role: "board",
  getToken: () => null,
  onState: render,
  onStatus: (text) => {
    document.getElementById("b-ws").textContent = text;
  },
  onAuthError: (msg) => {
    document.getElementById("b-ws").textContent = msg;
  },
});
