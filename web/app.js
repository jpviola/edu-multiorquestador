const els = {
  healthText: document.querySelector("#healthText"),
  backendState: document.querySelector("#backendState"),
  streamState: document.querySelector("#streamState"),
  turnCount: document.querySelector("#turnCount"),
  statusPill: document.querySelector("#statusPill"),
  studentName: document.querySelector("#studentName"),
  studentId: document.querySelector("#studentId"),
  subject: document.querySelector("#subject"),
  level: document.querySelector("#level"),
  sessionId: document.querySelector("#sessionId"),
  newSessionButton: document.querySelector("#newSessionButton"),
  finishButton: document.querySelector("#finishButton"),
  clearButton: document.querySelector("#clearButton"),
  messages: document.querySelector("#messages"),
  chatForm: document.querySelector("#chatForm"),
  messageInput: document.querySelector("#messageInput"),
  sendButton: document.querySelector("#sendButton"),
};

const state = {
  streaming: false,
  turns: 0,
  activeAssistantMessage: null,
};

function uuid() {
  if (crypto.randomUUID) return crypto.randomUUID();
  return `id-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function storageGet(key, fallback) {
  return localStorage.getItem(key) || fallback;
}

function storageSet(key, value) {
  localStorage.setItem(key, value);
}

function initializeSession() {
  els.studentName.value = storageGet("edu.studentName", "Estudiante");
  els.studentId.value = storageGet("edu.studentId", `student-${uuid().slice(0, 8)}`);
  els.subject.value = storageGet("edu.subject", "");
  els.level.value = storageGet("edu.level", "");
  els.sessionId.value = storageGet("edu.sessionId", `session-${uuid().slice(0, 8)}`);
}

function saveSessionFields() {
  storageSet("edu.studentName", els.studentName.value.trim() || "Estudiante");
  storageSet("edu.studentId", els.studentId.value.trim());
  storageSet("edu.subject", els.subject.value.trim());
  storageSet("edu.level", els.level.value.trim());
  storageSet("edu.sessionId", els.sessionId.value.trim());
}

function setStatus(text, mode = "idle") {
  els.streamState.textContent = text;
  els.statusPill.textContent = text;
  els.statusPill.classList.toggle("active", mode === "active");
  els.statusPill.classList.toggle("error", mode === "error");
}

function setBusy(isBusy) {
  state.streaming = isBusy;
  els.sendButton.disabled = isBusy;
  els.finishButton.disabled = isBusy;
  els.messageInput.disabled = isBusy;
}

function scrollMessages() {
  els.messages.scrollTop = els.messages.scrollHeight;
}

function typesetMath(element) {
  if (!window.MathJax?.typesetPromise) return;
  clearTimeout(element._mathTimer);
  element._mathTimer = setTimeout(() => {
    window.MathJax.typesetPromise([element]).catch(() => {});
  }, 180);
}

function markdownLite(text) {
  const escaped = text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");

  const lines = escaped.split("\n");
  const blocks = [];
  let paragraph = [];
  let list = [];
  let orderedList = [];
  let code = [];
  let math = [];
  let inCode = false;
  let inMath = false;

  const inline = (value) => value
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.*?)\*/g, "<em>$1</em>");

  const flushParagraph = () => {
    if (!paragraph.length) return;
    blocks.push(`<p>${paragraph.map(inline).join("<br>")}</p>`);
    paragraph = [];
  };

  const flushList = () => {
    if (!list.length) return;
    blocks.push(`<ul>${list.map((item) => `<li>${inline(item)}</li>`).join("")}</ul>`);
    list = [];
  };

  const flushOrderedList = () => {
    if (!orderedList.length) return;
    blocks.push(`<ol>${orderedList.map((item) => `<li>${inline(item)}</li>`).join("")}</ol>`);
    orderedList = [];
  };

  const flushCode = () => {
    if (!code.length) return;
    blocks.push(`<pre><code>${code.join("\n")}</code></pre>`);
    code = [];
  };

  const flushMath = () => {
    if (!math.length) return;
    blocks.push(`<div class="math-block">${math.join("\n")}</div>`);
    math = [];
  };

  const flushTextBlocks = () => {
    flushParagraph();
    flushList();
    flushOrderedList();
  };

  for (const line of lines) {
    const trimmed = line.trim();

    if (line.trim().startsWith("```")) {
      if (inCode) {
        flushCode();
        inCode = false;
      } else {
        flushTextBlocks();
        inCode = true;
      }
      continue;
    }

    if (inCode) {
      code.push(line);
      continue;
    }

    if (inMath) {
      math.push(line);
      if (trimmed.endsWith("$$")) {
        flushMath();
        inMath = false;
      }
      continue;
    }

    if (trimmed.startsWith("$$")) {
      flushTextBlocks();
      math.push(line);
      if (trimmed.endsWith("$$") && trimmed.length > 2) {
        flushMath();
      } else {
        inMath = true;
      }
      continue;
    }

    if (/^-{3,}$/.test(trimmed)) {
      flushTextBlocks();
      blocks.push("<hr>");
      continue;
    }

    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      flushTextBlocks();
      const level = heading[1].length + 2;
      blocks.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      continue;
    }

    const quote = line.match(/^>\s?(.+)$/);
    if (quote) {
      flushTextBlocks();
      blocks.push(`<blockquote>${inline(quote[1])}</blockquote>`);
      continue;
    }

    const bullet = line.match(/^\s*[-*]\s+(.+)$/);
    if (bullet) {
      flushParagraph();
      flushOrderedList();
      list.push(bullet[1]);
      continue;
    }

    const numbered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    if (numbered) {
      flushParagraph();
      flushList();
      orderedList.push(numbered[1]);
      continue;
    }

    if (!line.trim()) {
      flushTextBlocks();
      continue;
    }

    flushList();
    flushOrderedList();
    paragraph.push(line);
  }

  flushTextBlocks();
  flushCode();
  flushMath();

  return blocks.join("") || "<p></p>";
}

function addMessage(role, text = "") {
  const article = document.createElement("article");
  article.className = `message ${role}`;

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "E" : "T";

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.dataset.raw = text;
  bubble.innerHTML = markdownLite(text);

  article.append(avatar, bubble);
  els.messages.append(article);
  typesetMath(bubble);
  scrollMessages();
  return bubble;
}

function appendToBubble(bubble, text) {
  const current = bubble.dataset.raw || "";
  const next = current + text;
  bubble.dataset.raw = next;
  bubble.innerHTML = markdownLite(next);
  typesetMath(bubble);
  scrollMessages();
}

function parseSSEBuffer(buffer, onEvent) {
  const frames = buffer.split("\n\n");
  const remainder = frames.pop() || "";

  for (const frame of frames) {
    const lines = frame.split("\n");
    let eventName = "message";
    const dataLines = [];

    for (const line of lines) {
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }

    if (!dataLines.length) continue;

    try {
      onEvent(eventName, JSON.parse(dataLines.join("\n")));
    } catch (error) {
      onEvent("error", { content: `Evento invalido: ${error.message}`, metadata: {} });
    }
  }

  return remainder;
}

function handleStreamEvent(eventName, payload) {
  if (eventName === "status") {
    setStatus(payload.content || "Procesando", "active");
    return;
  }

  if (eventName === "token") {
    if (!state.activeAssistantMessage) {
      state.activeAssistantMessage = addMessage("assistant", "");
    }
    appendToBubble(state.activeAssistantMessage, payload.content || "");
    return;
  }

  if (eventName === "done") {
    state.turns = Number(payload.metadata?.turns || state.turns + 1);
    els.turnCount.textContent = String(state.turns);
    state.activeAssistantMessage = null;
    setStatus("Listo");
    return;
  }

  if (eventName === "error") {
    const message = payload.content || "Error de streaming";
    addMessage("assistant", message);
    state.activeAssistantMessage = null;
    setStatus("Error", "error");
  }
}

async function postStreamingMessage(message) {
  const body = {
    student_id: els.studentId.value.trim(),
    session_id: els.sessionId.value.trim(),
    student_name: els.studentName.value.trim() || "Estudiante",
    subject: els.subject.value.trim() || null,
    level: els.level.value.trim() || null,
    message,
  };

  const response = await fetch("/api/v1/tutor/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Accept": "text/event-stream",
    },
    body: JSON.stringify(body),
  });

  if (!response.ok || !response.body) {
    throw new Error(`HTTP ${response.status}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    buffer = parseSSEBuffer(buffer, handleStreamEvent);
  }

  if (buffer.trim()) parseSSEBuffer(`${buffer}\n\n`, handleStreamEvent);
}

async function sendMessage(event) {
  event.preventDefault();
  const message = els.messageInput.value.trim();
  if (!message || state.streaming) return;

  saveSessionFields();
  addMessage("user", message);
  els.messageInput.value = "";
  els.messageInput.style.height = "auto";
  state.activeAssistantMessage = addMessage("assistant", "");
  setBusy(true);
  setStatus("Generando", "active");

  try {
    await postStreamingMessage(message);
  } catch (error) {
    appendToBubble(state.activeAssistantMessage, `No se pudo conectar con el backend: ${error.message}`);
    setStatus("Error", "error");
  } finally {
    setBusy(false);
    if (els.statusPill.textContent !== "Error") setStatus("Listo");
    state.activeAssistantMessage = null;
    els.messageInput.focus();
  }
}

async function finishSession() {
  saveSessionFields();
  setBusy(true);
  setStatus("Guardando", "active");

  try {
    const response = await fetch("/api/v1/tutor/session/end", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        student_id: els.studentId.value.trim(),
        session_id: els.sessionId.value.trim(),
      }),
    });

    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);

    addMessage("assistant", data.result?.insights?.session_summary || data.result?.mensaje || "Sesion finalizada.");
    setStatus("Listo");
  } catch (error) {
    addMessage("assistant", `No se pudo finalizar la sesion: ${error.message}`);
    setStatus("Error", "error");
  } finally {
    setBusy(false);
  }
}

function newSession() {
  els.sessionId.value = `session-${uuid().slice(0, 8)}`;
  saveSessionFields();
  clearChat();
  state.turns = 0;
  els.turnCount.textContent = "0";
  setStatus("Listo");
}

function clearChat() {
  els.messages.innerHTML = "";
  state.activeAssistantMessage = null;
  addMessage("assistant", "Hola. ¿Qué quieres aprender hoy? Cuéntame la materia, el tema y el nivel en el que estás trabajando, y avanzamos paso a paso.");
}

async function refreshHealth() {
  try {
    const response = await fetch("/health");
    const data = await response.json();
    els.healthText.textContent = "Backend conectado";
    els.backendState.textContent = data.state_backend || "ok";
  } catch {
    els.healthText.textContent = "Backend no disponible";
    els.backendState.textContent = "-";
  }
}

function autoGrowTextarea() {
  els.messageInput.style.height = "auto";
  els.messageInput.style.height = `${Math.min(els.messageInput.scrollHeight, 160)}px`;
}

initializeSession();
refreshHealth();
setInterval(refreshHealth, 15000);

els.chatForm.addEventListener("submit", sendMessage);
els.finishButton.addEventListener("click", finishSession);
els.clearButton.addEventListener("click", clearChat);
els.newSessionButton.addEventListener("click", newSession);

[els.studentName, els.studentId, els.subject, els.level, els.sessionId].forEach((input) => {
  input.addEventListener("change", saveSessionFields);
});

els.messageInput.addEventListener("input", autoGrowTextarea);
els.messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    els.chatForm.requestSubmit();
  }
});
