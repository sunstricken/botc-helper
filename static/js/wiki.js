import {
  apiFetch,
  apiUrl,
  bindSheetClose,
  escapeHtml,
  teamBadgeClass,
  teamLabel,
} from "./common.js";
import { roleIcon, uiIcon } from "./icons.js";

const VALID_TABS = ["rules", "glossary", "scripts", "roles", "st"];
let wikiData = null;
let activeTab = "rules";
let activeScriptId = "trouble_brewing";
let editionFilter = "all";
let teamFilter = "all";
let searchQuery = "";
let activeRoleId = null;

const roleSheet = document.getElementById("role-sheet");
const closeRoleSheet = () => {
  activeRoleId = null;
  roleSheet.classList.add("hidden");
  syncUrl();
};
bindSheetClose(roleSheet, closeRoleSheet);
document.getElementById("role-sheet-close").innerHTML = uiIcon("close", 18);
document.getElementById("role-sheet-close").addEventListener("click", closeRoleSheet);

function parseInitialRoute() {
  const path = window.location.pathname;
  const match = path.match(/\/wiki\/role\/([a-z0-9_-]+)/i);
  const params = new URLSearchParams(window.location.search);
  const qRole = params.get("role");
  const qTab = params.get("tab");
  const qScript = params.get("script");
  const qEd = params.get("edition");

  if (match) {
    activeRoleId = match[1].toLowerCase();
    activeTab = "roles";
  } else if (qRole) {
    activeRoleId = qRole.toLowerCase();
    activeTab = "roles";
  } else if (qTab && VALID_TABS.includes(qTab)) {
    activeTab = qTab;
  }

  if (qScript) activeScriptId = qScript;
  if (qEd) editionFilter = qEd;
}

function syncUrl() {
  const base = (window.BOTC.base || "").replace(/\/$/, "");
  const params = new URLSearchParams();
  params.set("tab", activeTab);
  if (activeTab === "scripts" && activeScriptId) {
    params.set("script", activeScriptId);
  }
  if (activeTab === "roles") {
    if (editionFilter !== "all") params.set("edition", editionFilter);
    if (activeRoleId) params.set("role", activeRoleId);
  }
  const nextUrl = `${base}/wiki?${params.toString()}`;
  history.replaceState(null, "", nextUrl);
}

function switchTab(tab, updateHistory = true) {
  if (!VALID_TABS.includes(tab)) tab = "rules";
  activeTab = tab;
  document.querySelectorAll("#wiki-tabs .seg-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tab);
  });
  VALID_TABS.forEach((t) => {
    const el = document.getElementById(`tab-${t}`);
    if (el) el.classList.toggle("hidden", t !== tab);
  });
  if (updateHistory) syncUrl();
}

document.querySelectorAll("#wiki-tabs .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

function renderStars(level) {
  const n = Math.max(1, Math.min(3, Number(level) || 1));
  return "★".repeat(n) + "☆".repeat(3 - n);
}

function renderRulesTab(guides) {
  const cr = guides.core_rules || {};
  const ov = cr.overview || {};
  const dist = cr.distribution || {};
  const flow = cr.flow || {};
  const dv = cr.death_and_vote || {};
  const cl = cr.first_game_checklist || {};

  const el = document.getElementById("tab-rules");
  el.innerHTML = `
    <div class="card card-gold stack">
      <h2 class="wiki-h2">${uiIcon("clocktower", 20)} ${escapeHtml(ov.title || "游戏目标与两大阵营")}</h2>
      <p class="wiki-p">${escapeHtml(ov.summary || "")}</p>
      <div class="wiki-two-col">
        ${(ov.teams || [])
          .map(
            (t) => `
          <div class="card-sub stack" style="gap:6px; border-color:${t.team === "good" ? "rgba(79,134,247,0.4)" : "rgba(220,38,38,0.4)"};">
            <div class="row">
              <span class="badge ${t.team === "good" ? "good" : "evil"}">${escapeHtml(t.name)}</span>
              <span class="muted" style="font-size:12px;">${escapeHtml(t.subtypes)}</span>
            </div>
            <div style="font-size:13px;"><strong>胜利条件：</strong>${escapeHtml(t.goal)}</div>
            <div class="muted" style="font-size:12px;">${escapeHtml(t.note)}</div>
          </div>`
          )
          .join("")}
      </div>
      ${ov.special_win_note ? `<div class="muted" style="font-size:12px;">${escapeHtml(ov.special_win_note)}</div>` : ""}
    </div>

    <div class="card stack">
      <h2 class="wiki-h2">${uiIcon("users", 20)} ${escapeHtml(dist.title || "人数配比表")}</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>人数</th><th>镇民</th><th>外来者</th><th>爪牙</th><th>恶魔</th><th>说明</th></tr>
          </thead>
          <tbody>
            ${(dist.rows || [])
              .map(
                (r) => `
              <tr>
                <td><strong>${r.players} 人</strong></td>
                <td style="color:#93c5fd;">${r.townsfolk}</td>
                <td style="color:#67e8f9;">${r.outsider}</td>
                <td style="color:#fdba74;">${r.minion}</td>
                <td style="color:#fca5a5;">${r.demon}</td>
                <td class="muted">${escapeHtml(r.note || "")}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
      <ul class="wiki-list">
        ${(dist.notes || []).map((n) => `<li>${escapeHtml(n)}</li>`).join("")}
      </ul>
    </div>

    <div class="card stack">
      <h2 class="wiki-h2">${uiIcon("sun", 20)} ${escapeHtml(flow.title || "昼夜流程")}</h2>
      <div class="wiki-step-grid">
        ${(flow.steps || [])
          .map(
            (s) => `
          <div class="card-sub stack" style="gap:4px;">
            <strong style="color:#f6df8f; font-size:13px;">${escapeHtml(s.phase)}</strong>
            <div class="muted" style="font-size:12px; color:var(--text);">${escapeHtml(s.desc)}</div>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="card stack">
      <h2 class="wiki-h2">${uiIcon("hand", 20)} ${escapeHtml(dv.title || "死亡、幽灵票、处决与流放")}</h2>
      <div class="wiki-two-col">
        ${(dv.rules || [])
          .map(
            (r) => `
          <div class="card-sub stack" style="gap:4px;">
            <strong style="font-size:13px;">${escapeHtml(r.label)}</strong>
            <div class="muted" style="font-size:12px; line-height:1.55;">${escapeHtml(r.text)}</div>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="card card-gold stack">
      <h2 class="wiki-h2">${uiIcon("sparkles", 20)} ${escapeHtml(cl.title || "新手第一局行动清单")}</h2>
      <div class="wiki-two-col">
        <div class="card-sub stack" style="gap:6px;">
          <span class="badge good" style="align-self:flex-start;">拿到善良身份时</span>
          <ul class="wiki-list">${(cl.good || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
        </div>
        <div class="card-sub stack" style="gap:6px;">
          <span class="badge evil" style="align-self:flex-start;">拿到邪恶身份时</span>
          <ul class="wiki-list">${(cl.evil || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
        </div>
      </div>
    </div>
  `;
}

function renderGlossaryTab(guides) {
  const glossary = guides.glossary || [];
  const faq = guides.faq || [];
  const el = document.getElementById("tab-glossary");
  el.innerHTML = `
    <div class="card card-gold stack">
      <h2 class="wiki-h2">${uiIcon("book", 20)} 核心术语解析</h2>
      <div class="wiki-two-col">
        ${glossary
          .map(
            (g) => `
          <div class="card-sub stack" style="gap:5px;">
            <div class="space-between">
              <strong style="color:#f6df8f; font-size:14px;">${escapeHtml(g.term)}</strong>
              <span class="badge" style="font-size:10px;">${escapeHtml(g.en || "")}</span>
            </div>
            <div style="font-size:13px; line-height:1.55; color:var(--text);">${escapeHtml(g.desc)}</div>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="card stack">
      <h2 class="wiki-h2">${uiIcon("sparkles", 20)} 新手高频误区 Q&amp;A</h2>
      <div class="stack" style="gap:8px;">
        ${faq
          .map(
            (item, idx) => `
          <details class="clean-details" ${idx < 2 ? "open" : ""}>
            <summary><span style="color:var(--text);">${escapeHtml(item.q)}</span><span>${uiIcon("chevron", 14)}</span></summary>
            <div style="padding-bottom:12px; font-size:13px; color:var(--muted); line-height:1.6;">${escapeHtml(item.a)}</div>
          </details>`
          )
          .join("")}
      </div>
    </div>
  `;
}

function renderScriptsTab(guides) {
  const scripts = guides.scripts || [];
  const cur = scripts.find((s) => s.id === activeScriptId) || scripts[0];
  if (!cur) return;
  activeScriptId = cur.id;

  const el = document.getElementById("tab-scripts");
  el.innerHTML = `
    <div class="wiki-script-picker">
      ${scripts
        .map(
          (s) => `
        <button type="button" class="wiki-script-card ${s.id === cur.id ? "active" : ""}" data-script-pick="${escapeHtml(s.id)}">
          <div class="space-between" style="width:100%;">
            <strong style="font-size:15px;">${escapeHtml(s.name)}</strong>
            <span class="badge gold" style="font-size:10px;">${renderStars(s.difficulty)}</span>
          </div>
          <span class="muted" style="font-size:11px;">${escapeHtml(s.difficulty_label || "")} · ${escapeHtml(s.english_name || "")}</span>
        </button>`
        )
        .join("")}
    </div>

    <div class="card card-gold stack">
      <div class="space-between">
        <div>
          <h2 class="wiki-h2" style="margin-bottom:2px;">${escapeHtml(cur.name)} <span class="muted" style="font-size:13px; font-weight:400;">${escapeHtml(cur.english_name || "")}</span></h2>
          <div style="font-size:13px; color:#f6df8f;">${escapeHtml(cur.tagline || "")}</div>
        </div>
        <span class="badge gold">${escapeHtml(cur.difficulty_label || "")}</span>
      </div>
      <div class="muted" style="font-size:12px;"><strong>适合人群：</strong>${escapeHtml(cur.recommended_for || "")}</div>
      <div class="row">
        <a href="${escapeHtml(apiUrl(`/?mode=create&script=${encodeURIComponent(cur.id)}`))}" class="badge gold" style="text-decoration:none; padding:7px 14px;">用此剧本创建房间 →</a>
        <button type="button" class="secondary sm" id="wiki-jump-script-roles">查看本剧本全部角色</button>
      </div>
    </div>

    <div class="card stack">
      <h3 class="wiki-h3">${uiIcon("sparkles", 16)} 核心机制</h3>
      <ul class="wiki-list">${(cur.core_mechanics || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
    </div>

    <div class="wiki-two-col">
      <div class="card stack" style="border-color:rgba(79,134,247,0.35);">
        <h3 class="wiki-h3"><span class="badge good">善良阵营</span> 新手上手思路</h3>
        <ul class="wiki-list">${(cur.good_strategy || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
      </div>
      <div class="card stack" style="border-color:rgba(220,38,38,0.35);">
        <h3 class="wiki-h3"><span class="badge evil">邪恶阵营</span> 新手上手思路</h3>
        <ul class="wiki-list">${(cur.evil_strategy || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
      </div>
    </div>

    <div class="card stack">
      <h3 class="wiki-h3">${uiIcon("target", 16)} 关键盘逻辑与恶魔识别速查</h3>
      <div class="wiki-two-col">
        ${(cur.key_checks || [])
          .map(
            (kc) => `
          <div class="card-sub stack" style="gap:4px;">
            <strong style="color:#f6df8f; font-size:13px;">${escapeHtml(kc.title)}</strong>
            <div style="font-size:12px; color:var(--text); line-height:1.5;">${escapeHtml(kc.desc)}</div>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="card stack">
      <h3 class="wiki-h3">${uiIcon("grimoire", 16)} 说书人带本要点</h3>
      <ul class="wiki-list">${(cur.st_notes || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
    </div>
  `;

  el.querySelectorAll("[data-script-pick]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeScriptId = btn.dataset.scriptPick;
      renderScriptsTab(guides);
      syncUrl();
    });
  });
  const jumpBtn = document.getElementById("wiki-jump-script-roles");
  if (jumpBtn) {
    jumpBtn.addEventListener("click", () => {
      editionFilter = cur.id;
      teamFilter = "all";
      syncFilterButtons();
      renderRolesGrid();
      switchTab("roles");
    });
  }
}

function renderStGuideTab(guides) {
  const sg = guides.storyteller_guide || {};
  const el = document.getElementById("tab-st");
  el.innerHTML = `
    <div class="card card-gold stack">
      <h2 class="wiki-h2">${uiIcon("grimoire", 20)} ${escapeHtml(sg.title || "说书人快速上手手册")}</h2>
      <p class="wiki-p">${escapeHtml(sg.intro || "")}</p>
    </div>

    <div class="card stack">
      <h3 class="wiki-h3">${uiIcon("check", 16)} 开局前 5 步检查清单</h3>
      <div class="stack" style="gap:8px;">
        ${(sg.setup_steps || [])
          .map(
            (st) => `
          <div class="card-sub stack" style="gap:3px;">
            <strong style="color:#f6df8f; font-size:13px;">${escapeHtml(st.step)}</strong>
            <div class="muted" style="font-size:12px; color:var(--text);">${escapeHtml(st.desc)}</div>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="wiki-two-col">
      <div class="card stack">
        <h3 class="wiki-h3">${uiIcon("sparkles", 16)} 给假信息的 4 条黄金原则</h3>
        <div class="stack" style="gap:8px;">
          ${(sg.false_info_art || [])
            .map(
              (a) => `
            <div class="card-sub stack" style="gap:3px;">
              <strong style="font-size:13px;">${escapeHtml(a.title)}</strong>
              <div class="muted" style="font-size:12px;">${escapeHtml(a.desc)}</div>
            </div>`
            )
            .join("")}
        </div>
      </div>

      <div class="card stack">
        <h3 class="wiki-h3">${uiIcon("clock", 16)} 节奏与控场技巧</h3>
        <ul class="wiki-list">
          ${(sg.pacing_tips || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}
        </ul>
      </div>
    </div>

    <div class="card card-gold stack">
      <h3 class="wiki-h3">${uiIcon("crown", 16)} 《暗流涌动》新手推荐配置</h3>
      <div class="wiki-step-grid">
        ${(sg.recommended_setups || [])
          .map(
            (rs) => `
          <div class="card-sub stack" style="gap:6px;">
            <strong style="color:#f6df8f; font-size:14px;">${escapeHtml(rs.title)}</strong>
            <div class="row" style="gap:4px;">
              ${(rs.roles || []).map((rn) => `<span class="badge" style="font-size:11px;">${escapeHtml(rn)}</span>`).join("")}
            </div>
            <div class="muted" style="font-size:12px;"><strong>推荐不在场：</strong>${escapeHtml((rs.bluffs || []).join("、"))}</div>
            <div style="font-size:12px; line-height:1.5;">${escapeHtml(rs.note)}</div>
          </div>`
          )
          .join("")}
      </div>
    </div>
  `;
}

function syncFilterButtons() {
  document.querySelectorAll("#wiki-edition-filter .wiki-pill").forEach((b) => {
    b.classList.toggle("active", b.dataset.ed === editionFilter);
  });
  document.querySelectorAll("#wiki-team-filter .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.team === teamFilter);
  });
}

function fallbackGuideForRole(r) {
  if (r.team === "traveller") {
    return {
      summary: "旅行者 · 支持中途加入或 16–20 人扩展对局",
      how_it_works: [
        "旅行者的角色是公开的，但阵营（善良/邪恶）由说书人秘密指派。",
        "旅行者不计入“仅剩 2 名玩家存活则邪恶获胜”或红唇女郎接任人数。",
        "白天任意玩家（含死者）可发起流放投票，需全场总人数过半赞成；不消耗幽灵票且不占每日处决名额。",
      ],
      tips: ["结合你的强力公开能力积极参与讨论，用立场赢得信任或制造混乱。"],
      st_tips: ["记得根据当前阵营人数平衡来指定旅行者的善良/邪恶阵营。"],
    };
  }
  if (r.team === "fabled" || r.team === "loric") {
    return {
      summary: `${teamLabel(r.team)}角色 · 由说书人掌控的全局规则`,
      how_it_works: [
        "不会死亡、不会醉酒或中毒，也不计入任何阵营的胜负条件。",
        "用于改善对局体验、解决特殊人数/新手保护问题或引入全局机制变化。",
      ],
      tips: ["开局前留意说书人是否启用了该角色，理解它对常规规则的影响。"],
      st_tips: ["启用时应在公共广场或开局说明中清晰告知全员其生效方式。"],
    };
  }
  return {
    summary: `${r.edition_name || "扩展角色"} · ${teamLabel(r.team)}`,
    how_it_works: [
      r.first_night && r.other_night
        ? "每个夜晚（含首个夜晚）都会被唤醒执行能力。"
        : r.first_night
        ? "仅在首个夜晚被唤醒。"
        : r.other_night
        ? "从第二夜起（每个夜晚*）被唤醒。"
        : "被动或白天触发能力，夜晚不唤醒。",
      "若处于醉酒或中毒状态，该能力将失效或得到错误信息。",
    ],
    tips: ["仔细阅读能力文本中的条件与时机，结合白天讨论验证信息。"],
    st_tips: ["在自定义混搭剧本中使用时，请留意是否触发「灯神」相克规则。"],
  };
}

function openRoleSheet(roleId) {
  if (!wikiData) return;
  const r = (wikiData.roles || []).find((x) => x.id === roleId);
  if (!r) return;
  activeRoleId = r.id;
  syncUrl();

  const g = r.guide || fallbackGuideForRole(r);
  const nightBadge = r.first_night && r.other_night
    ? `<span class="badge gold">首夜 + 他夜</span>`
    : r.first_night
    ? `<span class="badge gold">仅首夜</span>`
    : r.other_night
    ? `<span class="badge">他夜*</span>`
    : `<span class="badge">白天 / 被动</span>`;

  document.getElementById("role-sheet-title").innerHTML =
    `<span class="seat-mini-disc team-${r.team}" style="width:30px; height:30px;">${roleIcon(r.id, r.team, 17)}</span> ${escapeHtml(r.name)}`;

  const jinxHtml = (r.jinxes && r.jinxes.length)
    ? `<div class="card-sub stack" style="gap:6px; border-color:rgba(245,158,11,0.45);">
        <strong style="font-size:12px; color:var(--warn);">相关相克规则（灯神）</strong>
        ${r.jinxes
          .map(
            (j) => `<div style="font-size:12px; line-height:1.5;"><strong>${escapeHtml(j.role1_name)} + ${escapeHtml(j.role2_name)}：</strong>${escapeHtml(j.reason)}</div>`
          )
          .join("")}
      </div>`
    : "";

  const remindersHtml = (r.reminders && r.reminders.length)
    ? `<div class="row" style="gap:4px;">
        <span class="muted" style="font-size:11px;">提示标记：</span>
        ${r.reminders.map((m) => `<span class="badge warn" style="font-size:10px; padding:1px 6px;">${escapeHtml(m)}</span>`).join("")}
      </div>`
    : "";

  document.getElementById("role-sheet-body").innerHTML = `
    <div class="stack">
      <div class="row" style="gap:6px;">
        <span class="badge ${teamBadgeClass(r.team)}">${teamLabel(r.team)}</span>
        <span class="badge">${escapeHtml(r.edition_name || "")}</span>
        ${nightBadge}
      </div>

      ${g.summary ? `<div style="font-size:14px; font-weight:700; color:#f6df8f;">${escapeHtml(g.summary)}</div>` : ""}

      <div class="card-sub stack" style="gap:6px;">
        <strong style="font-size:12px; color:var(--muted);">官方能力描述</strong>
        <div style="font-size:14px; line-height:1.6;">${escapeHtml(r.ability)}</div>
        ${remindersHtml}
      </div>

      ${
        g.how_it_works?.length
          ? `<div class="card-sub stack" style="gap:6px;">
              <strong style="font-size:13px; color:#f6df8f;">规则详解与运作边界</strong>
              <ul class="wiki-list">${g.how_it_works.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
            </div>`
          : ""
      }

      ${
        g.example
          ? `<div class="card-sub stack" style="gap:4px; border-color:rgba(212,175,55,0.35);">
              <strong style="font-size:12px; color:var(--gold);">实战范例</strong>
              <div style="font-size:13px; line-height:1.55;">${escapeHtml(g.example)}</div>
            </div>`
          : ""
      }

      ${
        g.tips?.length
          ? `<div class="card-sub stack" style="gap:6px;">
              <strong style="font-size:13px; color:#86efac;">新手上手攻略</strong>
              <ul class="wiki-list">${g.tips.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
            </div>`
          : ""
      }

      ${jinxHtml}

      ${
        g.st_tips?.length
          ? `<details class="clean-details">
              <summary><span>说书人裁决提示（点击展开）</span><span>${uiIcon("chevron", 14)}</span></summary>
              <div style="padding-bottom:10px;">
                <ul class="wiki-list">${g.st_tips.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
              </div>
            </details>`
          : ""
      }
    </div>
  `;
  roleSheet.classList.remove("hidden");
}

function renderRolesGrid() {
  if (!wikiData) return;
  const q = searchQuery.trim().toLowerCase();
  const filtered = (wikiData.roles || []).filter((r) => {
    if (editionFilter === "special") {
      if (r.edition !== "fabled" && r.edition !== "loric") return false;
    } else if (editionFilter !== "all" && r.edition !== editionFilter) {
      return false;
    }
    if (teamFilter !== "all" && r.team !== teamFilter) return false;
    if (q) {
      const hay = [
        r.id,
        r.name,
        r.ability,
        r.edition_name,
        r.guide?.summary || "",
        ...(r.guide?.how_it_works || []),
        ...(r.guide?.tips || []),
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById("wiki-role-count").textContent = `${filtered.length} 个角色`;
  const grid = document.getElementById("wiki-role-grid");
  if (!filtered.length) {
    grid.innerHTML = `<div class="card muted" style="grid-column:1 / -1; text-align:center; padding:24px;">未找到匹配的角色，请尝试其他关键词。</div>`;
    return;
  }

  grid.innerHTML = filtered
    .map((r) => {
      const preview = r.guide?.summary || r.ability;
      return `
        <button type="button" class="wiki-role-card team-${r.team}" data-open-role="${escapeHtml(r.id)}">
          <div class="wiki-role-head">
            <div class="script-card-icon team-${r.team}" style="width:38px; height:38px;">${roleIcon(r.id, r.team, 20)}</div>
            <div style="min-width:0; flex:1; text-align:left;">
              <div style="font-weight:700; font-size:14px; color:var(--text);">${escapeHtml(r.name)}</div>
              <div class="row" style="gap:4px; margin-top:2px;">
                <span class="badge ${teamBadgeClass(r.team)}" style="font-size:10px; padding:1px 6px;">${teamLabel(r.team)}</span>
                <span class="muted" style="font-size:10px;">${escapeHtml(r.edition_name || "")}</span>
              </div>
            </div>
          </div>
          <div class="wiki-role-desc">${escapeHtml(preview)}</div>
          <div class="row" style="gap:4px; margin-top:auto;">
            ${r.first_night ? '<span class="badge gold" style="font-size:10px; padding:1px 5px;">首夜</span>' : ""}
            ${r.other_night ? '<span class="badge" style="font-size:10px; padding:1px 5px;">他夜</span>' : ""}
            ${r.guide ? '<span class="badge ok" style="font-size:10px; padding:1px 5px;">含攻略</span>' : ""}
            ${r.jinxes?.length ? `<span class="badge warn" style="font-size:10px; padding:1px 5px;">${r.jinxes.length}相克</span>` : ""}
          </div>
        </button>`;
    })
    .join("");

  grid.querySelectorAll("[data-open-role]").forEach((btn) => {
    btn.addEventListener("click", () => openRoleSheet(btn.dataset.openRole));
  });
}

document.querySelectorAll("#wiki-edition-filter .wiki-pill").forEach((btn) => {
  btn.addEventListener("click", () => {
    editionFilter = btn.dataset.ed;
    syncFilterButtons();
    renderRolesGrid();
    syncUrl();
  });
});

document.querySelectorAll("#wiki-team-filter .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    teamFilter = btn.dataset.team;
    syncFilterButtons();
    renderRolesGrid();
  });
});

document.getElementById("wiki-role-search").addEventListener("input", (e) => {
  searchQuery = e.target.value;
  renderRolesGrid();
});

async function init() {
  parseInitialRoute();
  switchTab(activeTab, false);
  syncFilterButtons();
  try {
    wikiData = await apiFetch("/api/v1/wiki");
    document.getElementById("wiki-loading").classList.add("hidden");
    const guides = wikiData.guides || {};
    renderRulesTab(guides);
    renderGlossaryTab(guides);
    renderScriptsTab(guides);
    renderStGuideTab(guides);
    renderRolesGrid();
    if (activeRoleId) {
      openRoleSheet(activeRoleId);
    }
  } catch (err) {
    document.getElementById("wiki-loading").innerHTML =
      `<div style="color:#fca5a5;">加载百科失败：${escapeHtml(err.message)}</div>`;
  }
}

init();
