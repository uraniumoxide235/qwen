const messagesEl = document.getElementById("messages");
const emptyState = document.getElementById("empty-state");
const form = document.getElementById("chat-form");
const input = document.getElementById("chat-input");
const sendBtn = document.getElementById("send-btn");
const stopBtn = document.getElementById("stop-btn");
const convListEl = document.getElementById("conversation-list");
const modelSelect = document.getElementById("model-select");
const ollamaStatus = document.getElementById("ollama-status");

const tokenMeterEl = document.getElementById("token-meter");
const tokCtxEl = document.getElementById("tok-ctx");
const tokOutEl = document.getElementById("tok-out");
const tokSpeedEl = document.getElementById("tok-speed");

let currentConvId = null;
let conversations = [];
let streaming = false;
let activeController = null;
let renderQueued = false;
let pendingText = "";
let pendingEl = null;
let currentCtxChars = 0;

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/\x27/g, "&#39;");
}

function estimateTokens(str) {
  if (!str) return 0;
  const len = typeof str === "string" ? str.length : Number(str) || 0;
  return len ? Math.max(1, Math.ceil(len / 4)) : 0;
}


const toolActivityEl = document.getElementById("tool-activity");
let toolActivityTimer = null;

function showToolActivity(label, kind = "tool") {
  if (!toolActivityEl) return;
  const icon = kind === "web" ? "🌐" : kind === "tor" ? "🧅" : "⚙";
  toolActivityEl.textContent = `${icon} ${label}`;
  toolActivityEl.className = "tool-activity " + kind;
  toolActivityEl.hidden = false;
  if (toolActivityTimer) clearTimeout(toolActivityTimer);
  toolActivityTimer = setTimeout(() => {
    if (toolActivityEl) toolActivityEl.hidden = true;
  }, 6000);
}

function clearToolActivity() {
  if (!toolActivityEl) return;
  toolActivityEl.hidden = true;
}


const activityStreamEl = document.getElementById("activity-stream");
const activityLogEl = document.getElementById("activity-log");
const activitySummaryEl = document.getElementById("activity-summary");
let activityLines = 0;

function setActivitySummary(text) {
  if (activitySummaryEl) activitySummaryEl.textContent = text || "idle";
}

function logActivity(text, kind = "think") {
  if (!activityStreamEl || !activityLogEl) return;
  activityStreamEl.hidden = false;
  const line = document.createElement("div");
  line.className = "activity-line " + kind;
  const ts = new Date().toLocaleTimeString();
  line.innerHTML = `<span class="ts">${ts}</span><span>${escapeHtml(text)}</span>`;
  activityLogEl.appendChild(line);
  activityLogEl.scrollTop = activityLogEl.scrollHeight;
  activityLines++;
  setActivitySummary(text);
}

function clearActivity() {
  if (activityLogEl) activityLogEl.innerHTML = "";
  activityLines = 0;
}

const activityToggle = document.getElementById("activity-toggle");
if (activityToggle && activityLogEl) {
  activityToggle.addEventListener("click", () => {
    activityLogEl.style.display = activityLogEl.style.display === "none" ? "flex" : "none";
  });
}

function updateTokenMeter({ ctxChars = null, outText = null, streaming = false, startTime = null } = {}) {
  if (!tokenMeterEl) return;
  tokenMeterEl.classList.toggle("streaming", !!streaming);
  if (ctxChars !== null && ctxChars !== undefined && tokCtxEl) {
    tokCtxEl.textContent = "ctx: " + estimateTokens(ctxChars) + " tok";
  }
  if (outText !== null && tokOutEl) {
    const outTok = estimateTokens(outText);
    tokOutEl.textContent = "out: " + outTok + " tok";
    if (tokSpeedEl) {
      if (streaming && startTime) {
        const secs = Math.max(0.05, (performance.now() - startTime) / 1000);
        tokSpeedEl.textContent = (outTok / secs).toFixed(1) + " tok/s";
      } else if (!streaming) {
        tokSpeedEl.textContent = "0.0 tok/s";
      }
    }
  }
}

function renderMarkdown(raw) {
  const blocks = [];
  let text = raw.replace(/```([a-zA-Z0-9_+-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = blocks.length;
    const cleanCode = code.replace(/\n$/, "");
    const label = lang ? escapeHtml(lang) : "code";
    blocks.push(
      `<div class="code-block"><div class="code-header"><span class="code-lang">${label}</span><button type="button" class="code-copy-btn" data-code="${encodeURIComponent(cleanCode)}">Copy</button></div><pre><code>${escapeHtml(cleanCode)}</code></pre></div>`
    );
    return `\u0000${idx}\u0000`;
  });

  text = escapeHtml(text);
  text = text.replace(/`([^`]+)`/g, (_, c) => `<code>${c}</code>`);
  text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/\*([^*]+)\*/g, "<em>$1</em>");

  const paras = text.split(/\n{2,}/).map((p) => `<p>${p.replace(/\n/g, "<br>")}</p>`);
  let html = paras.join("");
  html = html.replace(/\u0000(\d+)\u0000/g, (_, idx) => blocks[Number(idx)]);
  return html;
}

function isNearBottom() {
  const gap = messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight;
  return gap < 80;
}

function scrollToBottom(force = false) {
  if (force || (qolState.autoScroll && isNearBottom())) messagesEl.scrollTop = messagesEl.scrollHeight;
}

function autoGrow() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 180) + "px";
}
input.addEventListener("input", autoGrow);

function clearMessages() {
  messagesEl.innerHTML = "";
}

function showEmptyState() {
  messagesEl.innerHTML = "";
  messagesEl.appendChild(emptyState);
}

function addMessageRow(role, content, { asHtml = false } = {}) {
  const row = document.createElement("div");
  row.className = `msg-row ${role}`;
  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "msg-avatar";
    avatar.textContent = "Q";
    row.appendChild(avatar);
  }
  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  const textEl = document.createElement("div");
  textEl.className = "message-text";
  textEl.innerHTML = asHtml ? content : renderMarkdown(content);
  bubble.appendChild(textEl);
  if (role === "assistant") {
    const actions = document.createElement("div");
    actions.className = "msg-actions";
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "msg-action";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", () => {
      navigator.clipboard.writeText(content).then(() => {
        copyBtn.textContent = "Copied";
        setTimeout(() => (copyBtn.textContent = "Copy"), 1200);
      });
    });
    actions.appendChild(copyBtn);
    bubble.appendChild(actions);
  }
  row.appendChild(bubble);
  messagesEl.appendChild(row);
  scrollToBottom(true);
  return textEl;
}

function addTypingRow() {
  const row = document.createElement("div");
  row.className = "msg-row assistant";
  row.innerHTML = `<div class="msg-avatar">Q</div><div class="message-bubble"><div class="message-text"><div class="typing-dots"><span></span><span></span><span></span></div></div></div>`;
  messagesEl.appendChild(row);
  scrollToBottom(true);
  return row.querySelector(".message-text");
}

function scheduleRender(el, text) {
  pendingEl = el;
  pendingText = text;
  if (renderQueued) return;
  renderQueued = true;
  requestAnimationFrame(() => {
    renderQueued = false;
    if (pendingEl) {
      pendingEl.innerHTML = renderMarkdown(pendingText);
      scrollToBottom();
    }
  });
}

async function loadConversations() {
  const res = await fetch("/api/conversations");
  conversations = await res.json();
  renderConvList();
}

function renderConvList() {
  convListEl.innerHTML = "";
  for (const c of conversations) {
    const item = document.createElement("div");
    item.className = "conv-item" + (c.id === currentConvId ? " active" : "");
    item.dataset.conversationId = c.id;
    item.innerHTML = `<span class="conv-title"></span><button class="conv-delete" title="Delete">&times;</button>`;
    item.querySelector(".conv-title").textContent = c.title || "New chat";
    item.addEventListener("click", (e) => {
      if (e.target.closest(".conv-delete")) return;
      openConversation(c.id);
    });
    item.querySelector(".conv-delete").addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch(`/api/conversations/${c.id}`, { method: "DELETE" });
      if (currentConvId === c.id) {
        currentConvId = null;
        window.__currentConvId = null;
        showEmptyState();
      }
      loadConversations();
    });
    convListEl.appendChild(item);
  }
}

async function openConversation(id) {
  currentConvId = id;
  window.__currentConvId = id;
  renderConvList();
  const res = await fetch(`/api/conversations/${id}`);
  const data = await res.json();
  clearMessages();
  if (data.conversation.model) modelSelect.value = data.conversation.model;
  const allText = data.messages.map((m) => m.content).join("\n");
  currentCtxChars = allText.length;
  updateTokenMeter({ ctxChars: currentCtxChars, outText: "", streaming: false });
  for (const m of data.messages) addMessageRow(m.role, m.content);
  if (data.messages.length === 0) showEmptyState();
  input.focus();
}

async function newConversation() {
  const res = await fetch("/api/conversations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: modelSelect.value }),
  });
  const conv = await res.json();
  await loadConversations();
  currentConvId = conv.id;
  window.__currentConvId = conv.id;
  renderConvList();
  currentCtxChars = 0;
  updateTokenMeter({ ctxChars: 0, outText: "", streaming: false });
  showEmptyState();
  input.focus();
}

document.getElementById("new-chat-btn").addEventListener("click", newConversation);

async function loadModels() {
  try {
    const res = await fetch("/api/models");
    const data = await res.json();
    modelSelect.innerHTML = "";
    if (data.ok && data.models.length) {
      for (const m of data.models) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        modelSelect.appendChild(opt);
      }
      ollamaStatus.textContent = "Ollama connected";
      ollamaStatus.className = "ollama-status ok";
    } else {
      ollamaStatus.textContent = "Ollama not reachable";
      ollamaStatus.className = "ollama-status err";
      const opt = document.createElement("option");
      opt.value = "qwen2.5:3b";
      opt.textContent = "qwen2.5:3b (default)";
      modelSelect.appendChild(opt);
    }
  } catch (e) {
    ollamaStatus.textContent = "Ollama not reachable";
    ollamaStatus.className = "ollama-status err";
  }
}

function setStreamingUI(active) {
  streaming = active;
  sendBtn.disabled = active;
  if (stopBtn) stopBtn.style.display = active ? "inline-flex" : "none";
}

async function stopGeneration() {
  if (!streaming) return;
  try { if (activeController) activeController.abort(); } catch (_) {}
  try {
    await fetch("/api/chat/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversation_id: String(currentConvId || "default") }),
    });
  } catch (_) {}
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || streaming) return;
  if (!currentConvId) await newConversation();

  input.value = "";
  autoGrow();
  addMessageRow("user", text);
  setStreamingUI(true);
  const typingEl = addTypingRow();
  let firstChunk = true;
  let fullText = "";
  activeController = new AbortController();
  const streamStart = performance.now();
  currentCtxChars += text.length;
  clearActivity();
  logActivity("Sending prompt to " + modelSelect.value + "…", "think");
  updateTokenMeter({ ctxChars: currentCtxChars, outText: "", streaming: true, startTime: streamStart });

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conversation_id: currentConvId,
        message: text,
        model: modelSelect.value,
      }),
      signal: activeController.signal,
    });
    if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const lines = buf.split("\n\n");
      buf = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const payload = line.slice(6);
        if (payload === "[DONE]") continue;
        let json;
        try { json = JSON.parse(payload); } catch { continue; }
        if (json.heartbeat) {
          const hb = json.heartbeat;
          setActivitySummary("● " + hb.state + " (" + hb.elapsed + "s)");
          logActivity("Heartbeat #" + hb.elapsed + "s: " + hb.state, "think");
          continue;
        }
        if (json.tool_activity) {
          const ta = json.tool_activity;
          const n = ta.name || "tool";
          const kind = n.includes("tor") ? "web" : (n.startsWith("web_") ? "web" : "tool");
          const detail = ta.query ? ("query: " + ta.query) : (ta.url ? ("url: " + ta.url) : "");
          logActivity("Calling " + n + (detail ? " (" + detail + ")" : ""), kind);
          const name = json.tool_activity.name || "tool";
          const extra = json.tool_activity.query ? `: ${json.tool_activity.query}` : (json.tool_activity.url ? `: ${json.tool_activity.url}` : "");
          showToolActivity(name + extra, kind);
          continue;
        }
        if (json.error) {
          typingEl.innerHTML = `<em class="msg-error">Error: ${escapeHtml(json.error)}</em>`;
          continue;
        }
        if (firstChunk) { typingEl.innerHTML = ""; firstChunk = false; logActivity("Streaming response…", "think"); }
        fullText += json.content;
        updateTokenMeter({ ctxChars: currentCtxChars, outText: fullText, streaming: true, startTime: streamStart });
        scheduleRender(typingEl, fullText);
      }
    }
  } catch (err) {
    if (err && err.name === "AbortError") {
      if (firstChunk) {
        typingEl.innerHTML = `<em class="msg-stopped">Stopped</em>`;
        logActivity("Generation stopped by user", "err");
      } else {
        scheduleRender(typingEl, fullText);
      }
    } else {
      typingEl.innerHTML = `<em class="msg-error">Error: ${escapeHtml(String(err))}</em>`;
      logActivity("Error: " + String(err), "err");
    }
  } finally {
    activeController = null;
    setStreamingUI(false);
    setTimeout(clearToolActivity, 4000);
    updateTokenMeter({ outText: fullText, streaming: false });
    setActivitySummary("done");
    if (fullText) {
      const bubble = typingEl.closest(".message-bubble");
      if (bubble && !bubble.querySelector(".msg-actions")) {
        const actions = document.createElement("div");
        actions.className = "msg-actions";
        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "msg-action";
        copyBtn.textContent = "Copy";
        copyBtn.addEventListener("click", () => {
          navigator.clipboard.writeText(fullText).then(() => {
            copyBtn.textContent = "Copied";
            setTimeout(() => (copyBtn.textContent = "Copy"), 1200);
          });
        });
        actions.appendChild(copyBtn);
        bubble.appendChild(actions);
      }
    }
    loadConversations();
    input.focus();
  }
});

if (stopBtn) stopBtn.addEventListener("click", (e) => { e.preventDefault(); stopGeneration(); });

input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && qolState.enterToSend) { e.preventDefault(); form.requestSubmit(); }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && streaming) { e.preventDefault(); stopGeneration(); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); newConversation(); }
});

document.addEventListener("click", (e) => {
  const btn = e.target.closest(".code-copy-btn");
  if (!btn) return;
  e.preventDefault();
  const raw = btn.getAttribute("data-code") || "";
  const text = decodeURIComponent(raw);
  navigator.clipboard.writeText(text).then(() => {
    const prev = btn.textContent;
    btn.textContent = "Copied!";
    btn.classList.add("copied");
    setTimeout(() => {
      btn.textContent = prev;
      btn.classList.remove("copied");
    }, 1400);
  });
});


const qolState = {
  enterToSend: true,
  autoScroll: true,
  sidebarWidth: 272,
  codeFontSize: 12.5,
  codeButtons: true,
  codeSaveAutocopy: false,
  streamFps: 60,
};

function applyQoL(s) {
  qolState.enterToSend = s.enter_to_send !== "0";
  qolState.autoScroll = s.auto_scroll !== "0";
  qolState.sidebarWidth = parseInt(s.sidebar_width || "272", 10) || 272;
  qolState.codeFontSize = parseFloat(s.code_font_size || "12.5") || 12.5;
  qolState.codeButtons = s.code_buttons !== "0";
  qolState.codeSaveAutocopy = s.code_save_autocopy === "1";
  qolState.streamFps = parseInt(s.stream_fps || "60", 10) || 60;
  document.documentElement.style.setProperty("--sidebar-width", qolState.sidebarWidth + "px");
  document.documentElement.style.setProperty("--code-font-size", qolState.codeFontSize + "px");
  const appEl = document.querySelector(".app");
  if (appEl) appEl.style.gridTemplateColumns = qolState.sidebarWidth + "px minmax(0, 1fr)";
}
window.__qolState = qolState;

async function loadQoLSettings() {
  try {
    const res = await fetch("/api/settings");
    const s = await res.json();
    applyQoL(s);
  } catch (_) {}
}
document.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" || e.shiftKey) return;
  if (!qolState.enterToSend) return;
  if (e.target && e.target.id === "chat-input") {
    e.preventDefault();
    const formEl = document.getElementById("chat-form");
    if (formEl) formEl.requestSubmit();
  }
}, true);

const settingsBtn = document.getElementById("settings-btn");
const settingsModal = document.getElementById("settings-modal");
const settingsClose = document.getElementById("settings-close");
const settingsCancel = document.getElementById("settings-cancel");
const settingsSave = document.getElementById("settings-save");

async function openSettings() {
  const res = await fetch("/api/settings");
  const s = await res.json();
  document.getElementById("set-ollama-url").value = s.ollama_url || "";
  document.getElementById("set-default-model").value = s.default_model || "";
  document.getElementById("set-system-prompt").value = s.system_prompt || "";
  document.getElementById("set-temperature").value = s.temperature || "0.7";
  document.getElementById("set-top-p").value = s.top_p || "0.9";
  document.getElementById("set-num-ctx").value = s.num_ctx || "4096";
  const resEl = document.getElementById("set-max-resource");
  if (resEl) {
    resEl.value = s.max_resource_percent || "80";
    document.getElementById("res-val").textContent = resEl.value + "%";
  }
  document.getElementById("set-snow-enabled").checked = s.snow_enabled !== "0";
  document.getElementById("set-sidebar-width").value = s.sidebar_width || "272";
  document.getElementById("set-code-font-size").value = s.code_font_size || "12.5";
  document.getElementById("set-max-history").value = s.max_history_chars || "28000";
  document.getElementById("set-keep-alive").value = s.keep_alive || "5m";
  document.getElementById("set-stream-fps").value = s.stream_fps || "60";
  document.getElementById("set-enter-to-send").checked = s.enter_to_send !== "0";
  document.getElementById("set-auto-scroll").checked = s.auto_scroll !== "0";
  document.getElementById("set-auto-title").checked = s.auto_title !== "0";
  document.getElementById("set-code-buttons").checked = s.code_buttons !== "0";
  document.getElementById("set-code-save-autocopy").checked = s.code_save_autocopy === "1";
  const netEl = document.getElementById("set-net-enabled");
  const torEl = document.getElementById("set-tor-enabled");
  netEl.value = s.net_enabled === "1" ? "1" : "0";
  torEl.value = s.tor_enabled === "1" ? "1" : "0";
  document.getElementById("net-val").textContent = netEl.value === "1" ? "ON" : "OFF";
  document.getElementById("tor-val").textContent = torEl.value === "1" ? "ON" : "OFF";
  torEl.disabled = netEl.value !== "1";
  settingsModal.hidden = false;
}

function closeSettings() {
  settingsModal.hidden = true;
}

async function saveSettings() {
  const payload = {
    ollama_url: document.getElementById("set-ollama-url").value.trim(),
    default_model: document.getElementById("set-default-model").value.trim(),
    system_prompt: document.getElementById("set-system-prompt").value,
    temperature: document.getElementById("set-temperature").value,
    top_p: document.getElementById("set-top-p").value,
    num_ctx: document.getElementById("set-num-ctx").value,
    max_resource_percent: document.getElementById("set-max-resource") ? document.getElementById("set-max-resource").value : "80",
    snow_enabled: document.getElementById("set-snow-enabled").checked ? "1" : "0",
    sidebar_width: document.getElementById("set-sidebar-width").value,
    code_font_size: document.getElementById("set-code-font-size").value,
    max_history_chars: document.getElementById("set-max-history").value,
    keep_alive: document.getElementById("set-keep-alive").value,
    stream_fps: document.getElementById("set-stream-fps").value,
    enter_to_send: document.getElementById("set-enter-to-send").checked ? "1" : "0",
    auto_scroll: document.getElementById("set-auto-scroll").checked ? "1" : "0",
    auto_title: document.getElementById("set-auto-title").checked ? "1" : "0",
    code_buttons: document.getElementById("set-code-buttons").checked ? "1" : "0",
    code_save_autocopy: document.getElementById("set-code-save-autocopy").checked ? "1" : "0",
    net_enabled: document.getElementById("set-net-enabled").value,
    tor_enabled: document.getElementById("set-tor-enabled").value,
  };
  const res = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    closeSettings();
    applyQoL({
      sidebar_width: document.getElementById("set-sidebar-width").value,
      code_font_size: document.getElementById("set-code-font-size").value,
      enter_to_send: document.getElementById("set-enter-to-send").checked ? "1" : "0",
      auto_scroll: document.getElementById("set-auto-scroll").checked ? "1" : "0",
      code_buttons: document.getElementById("set-code-buttons").checked ? "1" : "0",
      code_save_autocopy: document.getElementById("set-code-save-autocopy").checked ? "1" : "0",
      stream_fps: document.getElementById("set-stream-fps").value,
    });
    if (window.__setSnowEnabled) window.__setSnowEnabled(document.getElementById("set-snow-enabled").checked);
    await loadModels();
  }
}

if (settingsBtn) settingsBtn.addEventListener("click", openSettings);
if (settingsClose) settingsClose.addEventListener("click", closeSettings);
if (settingsCancel) settingsCancel.addEventListener("click", closeSettings);
if (settingsSave) settingsSave.addEventListener("click", saveSettings);
if (settingsModal) {
  settingsModal.addEventListener("click", (e) => {
    if (e.target === settingsModal) closeSettings();
  });
}

(async function init() {
  await loadQoLSettings();
  await loadModels();
  await loadConversations();
  showEmptyState();
  currentCtxChars = 0;
  updateTokenMeter({ ctxChars: 0, outText: "", streaming: false });
  input.focus();
})();

document.addEventListener("input", (e) => {
  if (e.target.id === "set-net-enabled") {
    const on = e.target.value === "1";
    document.getElementById("net-val").textContent = on ? "ON" : "OFF";
    const torEl = document.getElementById("set-tor-enabled");
    if (!on) {
      torEl.value = "0";
      document.getElementById("tor-val").textContent = "OFF";
    }
    torEl.disabled = !on;
  }
  if (e.target.id === "set-tor-enabled") {
    const on = e.target.value === "1";
    document.getElementById("tor-val").textContent = on ? "ON" : "OFF";
  }
});

// ---------- global stop wiring ----------
window.addEventListener("qwen:abort", () => {
  try { if (activeController) activeController.abort(); } catch (_) {}
  stopGeneration();
});

document.addEventListener("input", (e) => {
  if (e.target.id === "set-max-resource") {
    document.getElementById("res-val").textContent = e.target.value + "%";
  }
});
