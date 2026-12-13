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
  el.style.display = "block";
  clearTimeout(el._timer);
  el._timer = setTimeout(() => {
    el.style.display = "none";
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
    }[team] || team || "未知"
  );
}

export function teamBadgeClass(team) {
  if (team === "townsfolk" || team === "outsider") return "good";
  if (team === "minion" || team === "demon") return "evil";
  return "";
}

export function phaseLabel(phase, dayNum, nightNum) {
  switch (phase) {
    case "lobby":
      return "准备大厅";
    case "setup":
      return "已发牌·等待入夜";
    case "night":
      return `第 ${nightNum} 夜`;
    case "dawn":
      return `第 ${dayNum} 天·黎明`;
    case "day":
      return `第 ${dayNum} 天·白天`;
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

export function createRoomSocket({ code, role, getToken, onState, onStatus, onAuthError }) {
  let ws = null;
  let closedByUser = false;
  let backoffMs = 1000;
  let lastMessageTs = Date.now();
  let watchdogTimer = null;
  let clientPingTimer = null;
  let reqSeq = 1;
  const pending = new Map();

  function setStatus(text) {
    if (onStatus) onStatus(text);
  }

  function clearTimers() {
    clearInterval(watchdogTimer);
    clearInterval(clientPingTimer);
  }

  function scheduleReconnect() {
    if (closedByUser) return;
    const wait = backoffMs;
    backoffMs = Math.min(10000, backoffMs * 2);
    setStatus(`连接断开，${Math.round(wait / 1000)}秒后重连...`);
    setTimeout(connect, wait);
  }

  function connect() {
    if (closedByUser) return;
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    setStatus("正在连接...");
    ws = new WebSocket(wsUrl(code));

    ws.onopen = () => {
      lastMessageTs = Date.now();
      backoffMs = 1000;
      const token = getToken ? getToken() : null;
      ws.send(JSON.stringify({ type: "auth", role, token }));
      setStatus("已连接");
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
      } else if (msg.type === "error") {
        if (onAuthError) onAuthError(msg.detail || "鉴权失败");
      }
    };

    ws.onclose = (ev) => {
      clearTimers();
      for (const [, p] of pending) p.reject(new Error("连接已断开"));
      pending.clear();
      if (ev.code === 4001 || ev.code === 4002 || ev.code === 4004) {
        if (onAuthError) onAuthError(ev.reason || "连接被拒绝");
        return;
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
