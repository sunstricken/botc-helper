window.BOTC = window.BOTC || { base: "", code: "" };

(function () {
  // Prevent long-press context menu outside form inputs
  document.addEventListener("contextmenu", (e) => {
    const tag = (e.target && e.target.tagName) || "";
    if (!["INPUT", "TEXTAREA", "SELECT"].includes(tag)) {
      e.preventDefault();
    }
  });
})();

export const BASE_DISTRIBUTION = {
  5: [3, 0, 1, 1],
  6: [3, 1, 1, 1],
  7: [5, 0, 1, 1],
  8: [5, 1, 1, 1],
  9: [5, 2, 1, 1],
  10: [7, 0, 2, 1],
  11: [7, 1, 2, 1],
  12: [7, 2, 2, 1],
  13: [9, 0, 3, 1],
  14: [9, 1, 3, 1],
  15: [9, 2, 3, 1],
};

export function computeExpectedCounts(seats, script) {
  const stdSeats = (seats || []).filter((s) => !s.is_traveller);
  const travellerCount = (seats || []).length - stdSeats.length;
  const n = stdSeats.length;
  const base = BASE_DISTRIBUTION[n];
  const actual = { townsfolk: 0, outsider: 0, minion: 0, demon: 0 };
  const roles = (script && script.roles) || [];
  const roleMap = new Map(roles.map((r) => [r.id, r]));
  const mods = [];

  for (const s of stdSeats) {
    if (!s.role_id) continue;
    const r = roleMap.get(s.role_id);
    if (!r) continue;
    if (actual[r.team] !== undefined) actual[r.team] += 1;
    if (r.setup_modifier) mods.push(r);
  }

  if (!base) {
    return { supported: false, count: n, travellerCount, actual, expected: null, modifiers: [] };
  }

  const expected = {
    townsfolk: base[0],
    outsider: base[1],
    minion: base[2],
    demon: base[3],
  };
  const modifierLabels = [];
  for (const r of mods) {
    const parts = [];
    for (const [team, delta] of Object.entries(r.setup_modifier)) {
      if (expected[team] !== undefined) expected[team] = Math.max(0, expected[team] + delta);
      parts.push(`${teamLabel(team)}${delta >= 0 ? "+" : ""}${delta}`);
    }
    if (parts.length) modifierLabels.push(`${r.name}：${parts.join("、")}`);
  }

  return { supported: true, count: n, travellerCount, actual, expected, modifiers: modifierLabels };
}

const RECENT_KEY = "botc.recent";

export function getRecentRooms() {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
    return Array.isArray(list) ? list.slice(0, 6) : [];
  } catch (_) {
    return [];
  }
}

export function saveRecentRoom({ code, role, scriptName = "" }) {
  if (!code) return;
  try {
    const norm = String(code).toUpperCase();
    const list = getRecentRooms().filter((x) => !(x.code === norm && x.role === role));
    list.unshift({ code: norm, role, scriptName, ts: Date.now() });
    localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, 6)));
  } catch (_) {}
}

export function removeRecentRoom(code) {
  if (!code) return;
  try {
    const norm = String(code).toUpperCase();
    const list = getRecentRooms().filter((x) => String(x.code || "").toUpperCase() !== norm);
    localStorage.setItem(RECENT_KEY, JSON.stringify(list));
  } catch (_) {}
}

export function bindSheetClose(backdropEl, onClose) {
  if (!backdropEl || backdropEl.dataset.closeBound === "1") return;
  backdropEl.dataset.closeBound = "1";
  backdropEl.addEventListener("click", (e) => {
    if (e.target === backdropEl) onClose();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !backdropEl.classList.contains("hidden")) {
      onClose();
    }
  });
}

export async function copyText(text, successMsg = "已复制到剪贴板") {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    showToast(successMsg);
  } catch (_) {
    showToast("复制失败，请手动长按复制");
  }
}

export function apiUrl(path) {
  const base = (window.BOTC.base || "").replace(/\/$/, "");
  return `${base}${path}`;
}

export function wsUrl(code) {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const base = (window.BOTC.base || "").replace(/\/$/, "");
  return `${proto}//${window.location.host}${base}/ws/${encodeURIComponent(code)}`;
}

export function showToast(msg, durationMs = 2600) {
  let el = document.getElementById("botc-toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "botc-toast";
    el.className = "toast";
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(el._timer);
  el._timer = setTimeout(() => {
    el.classList.remove("show");
  }, durationMs);
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function teamLabel(team) {
  return (
    {
      townsfolk: "镇民",
      outsider: "外来者",
      minion: "爪牙",
      demon: "恶魔",
      traveller: "旅行者",
      fabled: "传奇",
      loric: "奇遇",
    }[team] || team || "未知"
  );
}

export function teamBadgeClass(team) {
  if (team === "townsfolk" || team === "outsider") return "good";
  if (team === "minion" || team === "demon") return "evil";
  if (team === "traveller") return "traveller";
  if (team === "fabled") return "gold";
  if (team === "loric") return "loric";
  return "";
}

export function phaseLabel(phase, dayNum, nightNum) {
  switch (phase) {
    case "lobby":
      return "准备大厅";
    case "setup":
      return "已发牌·待入夜";
    case "night":
      return `第 ${nightNum} 夜`;
    case "dawn":
      return `第 ${Math.max(nightNum || 0, (dayNum || 0) + 1)} 天·黎明`;
    case "day":
      return `第 ${dayNum} 天`;
    case "ended":
      return "游戏结束";
    default:
      return phase;
  }
}

export function bindReveal(el) {
  if (!el || el.dataset.revealBound === "1") return;
  el.dataset.revealBound = "1";
  const show = (e) => {
    e.preventDefault();
    el.classList.add("revealed");
  };
  const hide = () => {
    el.classList.remove("revealed");
  };
  el.addEventListener("pointerdown", show);
  el.addEventListener("pointerup", hide);
  el.addEventListener("pointercancel", hide);
  el.addEventListener("pointerleave", hide);
}

export function vibrateCard() {
  try {
    if (navigator.vibrate) navigator.vibrate(200);
  } catch (_) {}
}

let _wakeLock = null;
export async function requestWakeLock() {
  try {
    if ("wakeLock" in navigator && !_wakeLock) {
      _wakeLock = await navigator.wakeLock.request("screen");
      _wakeLock.addEventListener("release", () => {
        _wakeLock = null;
      });
    }
  } catch (_) {}
}

export async function apiFetch(path, options = {}) {
  const res = await fetch(apiUrl(path), {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `请求失败 (${res.status})`);
  }
  return data;
}

export function createRoomSocket({
  code,
  role,
  getToken,
  onState,
  onStatus,
  onAuthError,
  onRoomClosed,
}) {
  let ws = null;
  let closedByUser = false;
  let roomClosedHandled = false;
  let backoffMs = 1000;
  let lastMessageTs = Date.now();
  let watchdogTimer = null;
  let clientPingTimer = null;
  let reqSeq = 1;
  const pending = new Map();

  function handleRoomClosed(reason) {
    if (roomClosedHandled) return;
    roomClosedHandled = true;
    closedByUser = true;
    clearTimers();
    for (const [, p] of pending) p.reject(new Error(reason || "房间已解散"));
    pending.clear();
    setStatus("已解散", "offline");
    if (onRoomClosed) onRoomClosed(reason || "房间已解散");
    else if (onAuthError) onAuthError(reason || "房间已解散");
  }

  function setStatus(text, state = "connecting") {
    if (onStatus) onStatus(text, state);
  }

  function clearTimers() {
    clearInterval(watchdogTimer);
    clearInterval(clientPingTimer);
  }

  function scheduleReconnect() {
    if (closedByUser) return;
    const wait = backoffMs;
    backoffMs = Math.min(10000, backoffMs * 2);
    setStatus(`${Math.round(wait / 1000)}s 重连`, "offline");
    setTimeout(connect, wait);
  }

  function connect() {
    if (closedByUser) return;
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    setStatus("连接中", "connecting");
    ws = new WebSocket(wsUrl(code));

    ws.onopen = () => {
      lastMessageTs = Date.now();
      backoffMs = 1000;
      const token = getToken ? getToken() : null;
      ws.send(JSON.stringify({ type: "auth", role, token }));
      setStatus("已连接", "online");
      clearTimers();
      clientPingTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 20000);
      watchdogTimer = setInterval(() => {
        if (Date.now() - lastMessageTs > 60000 && ws) {
          try {
            ws.close();
          } catch (_) {}
        }
      }, 10000);
    };

    ws.onmessage = (event) => {
      lastMessageTs = Date.now();
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (_) {
        return;
      }
      if (msg.type === "ping") {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "pong" }));
        }
      } else if (msg.type === "state") {
        if (onState) onState(msg.view, msg.version);
      } else if (msg.type === "ack") {
        const resolver = pending.get(msg.req_id);
        if (resolver) {
          pending.delete(msg.req_id);
          if (msg.ok) resolver.resolve(msg.result);
          else resolver.reject(new Error(msg.error || "操作失败"));
        }
      } else if (msg.type === "room_closed") {
        handleRoomClosed(msg.reason || "房间已解散");
      } else if (msg.type === "error") {
        if (onAuthError) onAuthError(msg.detail || "鉴权失败");
      }
    };

    ws.onclose = (ev) => {
      clearTimers();
      for (const [, p] of pending) p.reject(new Error("连接已断开"));
      pending.clear();
      if (roomClosedHandled) return;
      if (ev.code === 4010 || ev.code === 4004) {
        handleRoomClosed(ev.reason || "房间不存在或已解散");
        return;
      }
      if (ev.code === 4001 || ev.code === 4002) {
        setStatus(ev.reason || "已拒绝", "offline");
        if (onAuthError) onAuthError(ev.reason || "连接被拒绝");
        return;
      }
      if (ev.code === 4029) {
        setStatus("连接数已满", "offline");
        backoffMs = Math.max(backoffMs, 5000);
      }
      scheduleReconnect();
    };

    ws.onerror = () => {
      try {
        ws.close();
      } catch (_) {}
    };
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && !closedByUser) {
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        backoffMs = 1000;
        connect();
      } else {
        ws.send(JSON.stringify({ type: "ping" }));
      }
    }
  });

  function sendAction(action, payload = {}) {
    return new Promise((resolve, reject) => {
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        reject(new Error("WebSocket 尚未连接"));
        return;
      }
      const req_id = `r${reqSeq++}`;
      pending.set(req_id, { resolve, reject });
      ws.send(JSON.stringify({ type: "action", action, payload, req_id }));
      setTimeout(() => {
        if (pending.has(req_id)) {
          pending.delete(req_id);
          reject(new Error("请求超时"));
        }
      }, 10000);
    });
  }

  function close() {
    closedByUser = true;
    clearTimers();
    if (ws) ws.close();
  }

  connect();
  return { sendAction, close, reconnect: connect };
}
