const state = {
  userId: null,
  sessionId: null,
  personaId: null,
  connected: false,
  lastUpdateMessageId: null,
  updateTimer: null,
  updatesIntervalMs: 6000,
  historyMessages: [],
  historyVisibleCount: 0,
  pendingTasks: {},
  config: {
    enforceTestUserOnly: true,
    testUserId: "test",
  },
};

const userIdInput = document.getElementById("userId");
const personaSelect = document.getElementById("personaSelect");
const statusText = document.getElementById("statusText");
const affectionText = document.getElementById("affectionText");
const relationshipText = document.getElementById("relationshipText");
const chatTitle = document.getElementById("chatTitle");
const historyControlsEl = document.getElementById("historyControls");
const expandHistoryBtn = document.getElementById("expandHistoryBtn");
const historyMetaEl = document.getElementById("historyMeta");
const messagesEl = document.getElementById("messages");
const messageInput = document.getElementById("messageInput");
const connectBtn = document.getElementById("connectBtn");
const clearBtn = document.getElementById("clearBtn");
const composer = document.getElementById("composer");
const sendBtn = document.getElementById("sendBtn");
const sceneButtons = Array.from(document.querySelectorAll(".scene-btn"));
const privateStyleSelect = document.getElementById("privateStyleSelect");
const privateEnvironmentSelect = document.getElementById("privateEnvironmentSelect");
const testAffectionInput = document.getElementById("testAffectionInput");
const testRelationshipSelect = document.getElementById("testRelationshipSelect");
const applyStateBtn = document.getElementById("applyStateBtn");
const imageUploadInput = document.getElementById("imageUploadInput");
const sendImageBtn = document.getElementById("sendImageBtn");
const voicePreviewInput = document.getElementById("voicePreviewInput");
const voicePreviewBtn = document.getElementById("voicePreviewBtn");
const voicePreviewPlayer = document.getElementById("voicePreviewPlayer");
const userQueueDebugEl = document.getElementById("userQueueDebug");
const aiQueueDebugEl = document.getElementById("aiQueueDebug");
const proactiveBtn = document.getElementById("proactiveBtn");
const HISTORY_PAGE_SIZE = 12;

function randomUserId() {
  return `test_${Math.floor(Math.random() * 10000)}`;
}

function determineUserId() {
  if (state.config.enforceTestUserOnly) {
    return state.config.testUserId;
  }
  return randomUserId();
}

function applyUserId() {
  if (!userIdInput) {
    return;
  }
  userIdInput.value = determineUserId();
  const lockInput = state.config.enforceTestUserOnly;
  userIdInput.readOnly = lockInput;
  userIdInput.disabled = lockInput;
}

async function loadConfig() {
  try {
    const config = await fetchJson("/api/v1/config");
    state.config = {
      enforceTestUserOnly: config.enforce_test_user_only,
      testUserId: config.test_user_id,
    };
  } catch (error) {
    console.warn("Failed to load config; falling back to defaults.", error);
  }
}

function setStatus(text) {
  if (statusText) {
    statusText.textContent = text;
  }
}

function updateQueueDebug(user = "idle", ai = "idle") {
  if (userQueueDebugEl) {
    userQueueDebugEl.textContent = user;
  }
  if (aiQueueDebugEl) {
    aiQueueDebugEl.textContent = ai;
  }
}

function pendingTaskCount() {
  return Object.keys(state.pendingTasks || {}).length;
}

function appendBubble(role, text, imageUrl = null, audioUrl = null) {
  const bubble = document.createElement("div");
  bubble.className = `bubble ${role}`;
  bubble.textContent = text;

  if (imageUrl) {
    const img = document.createElement("img");
    img.src = normalizeImageUrl(imageUrl);
    img.alt = "Generated image";
    img.loading = "lazy";
    img.addEventListener("error", () => {
      const failedUrl = img.src;
      img.remove();
      const errorText = document.createElement("div");
      errorText.className = "img-error";
      errorText.textContent = `[Image load failed] ${failedUrl}`;
      bubble.appendChild(errorText);
    });
    bubble.appendChild(img);
  }
  if (audioUrl) {
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = normalizeImageUrl(audioUrl);
    bubble.appendChild(audio);
  }

  messagesEl.appendChild(bubble);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function clearMessages() {
  messagesEl.innerHTML = "";
  state.historyMessages = [];
  state.historyVisibleCount = 0;
  state.lastUpdateMessageId = null;
  state.pendingTasks = {};
  historyControlsEl?.classList.add("hidden");
  if (historyMetaEl) {
    historyMetaEl.textContent = "";
  }
}

function renderVisibleHistory() {
  messagesEl.innerHTML = "";
  const total = state.historyMessages.length;
  const visible = Math.min(state.historyVisibleCount, total);

  if (!total) {
    historyControlsEl?.classList.add("hidden");
    if (expandHistoryBtn) {
      expandHistoryBtn.disabled = true;
    }
    if (historyMetaEl) {
      historyMetaEl.textContent = "";
    }
    appendBubble("system", "No messages yet. Start chatting.");
    return;
  }

  const visibleMessages = state.historyMessages.slice(-visible);
  for (const message of visibleMessages) {
    appendBubble(
      message.role === "user" ? "user" : "ai",
      message.content || "",
      message.image_url || null,
      message.audio_url || null,
    );
  }

  const lastId = state.historyMessages.reduce((maxId, message) => {
    if (!message.message_id) {
      return maxId;
    }
    return Math.max(maxId, message.message_id);
  }, state.lastUpdateMessageId || 0);
  state.lastUpdateMessageId = lastId;

  if (historyMetaEl) {
    historyMetaEl.textContent = `Showing ${visible} of ${total}`;
  }

  const hasMore = visible < total;
  historyControlsEl?.classList.toggle("hidden", !hasMore);
  if (expandHistoryBtn) {
    expandHistoryBtn.disabled = !hasMore;
  }
}

function normalizeImageUrl(imageUrl) {
  if (!imageUrl) {
    return null;
  }

  if (/^https?:\/\//i.test(imageUrl) || imageUrl.startsWith("data:")) {
    return imageUrl;
  }

  if (imageUrl.startsWith("//")) {
    return `${window.location.protocol}${imageUrl}`;
  }

  if (imageUrl.startsWith("/")) {
    return `${window.location.origin}${imageUrl}`;
  }

  return `${window.location.origin}/${String(imageUrl).replace(/^\.?\//, "")}`;
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body.detail || body.message || `${response.status} ${response.statusText}`;
    throw new Error(detail);
  }
  return body;
}

function renderHistory(messages = []) {
  state.historyMessages = messages;
  state.historyVisibleCount = Math.min(messages.length, HISTORY_PAGE_SIZE);
  renderVisibleHistory();
}

async function loadPersonas() {
  const personas = await fetchJson("/api/v1/personas");
  personaSelect.innerHTML = "";
  personas.forEach((persona) => {
    const option = document.createElement("option");
    option.value = persona.persona_id;
    option.textContent = persona.name || persona.persona_id;
    personaSelect.appendChild(option);
  });
  if (personas.length > 0) {
    state.personaId = personas[0].persona_id;
    chatTitle.textContent = `Chat with ${personas[0].name || personas[0].persona_id}`;
  }
}

async function connectSession() {
  const userId = userIdInput.value.trim();
  const personaId = personaSelect.value;
  if (!userId || !personaId) {
    throw new Error("User ID and persona are required.");
  }

  setStatus("Connecting...");
  updateQueueDebug("connecting", "idle");
  const session = await fetchJson("/api/v1/session/init", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: userId,
      persona_id: personaId,
      user_name: userId,
    }),
  });

  state.sessionId = session.id;
  state.personaId = session.persona_id;
  state.connected = true;
  state.lastUpdateMessageId = session.last_proactive_at ? session.lastUpdateMessageId : state.lastUpdateMessageId;
  affectionText.textContent = Number(session.affection).toFixed(1);
  relationshipText.textContent = session.relationship_stage || "--";
  setStatus("Connected");
  updateQueueDebug("connected", "idle");
  chatTitle.textContent = `Chat with ${personaSelect.selectedOptions[0]?.text || personaId}`;
  return session.id;
}

async function loadAndRenderHistory(sessionId) {
  if (!sessionId) {
    return;
  }
  const history = await fetchJson(`/api/v1/chat/history/${sessionId}`);
  renderHistory(history);
}

async function sendMessage(event) {
  if (event) {
    event.preventDefault();
  }
  const text = messageInput.value.trim();
  if (!text || !state.sessionId) {
    return;
  }
  messageInput.value = "";
  appendBubble("user", text);
  updateQueueDebug(`queued:${pendingTaskCount() + 1}`, "scheduled");

  try {
    const receipt = await fetchJson("/api/v1/chat/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: userIdInput.value.trim(),
        persona_id: state.personaId,
        message: text,
        source: "debug_web",
      }),
    });
    state.pendingTasks[receipt.task_id] = {
      status: receipt.status || "pending",
      queued_at: receipt.queued_at || "",
      preview: text.slice(0, 60),
    };
    updateQueueDebug(`queued:${pendingTaskCount()}`, "processing");
  } catch (error) {
    appendBubble("system", `Send failed: ${error.message}`);
    setStatus("Error");
  }
}

function displayAiMessage(payload) {
  const content = `${payload.scenario_triggered ? `[${payload.scenario_triggered}] ` : ""}${payload.content || ""}`.trim();
  appendBubble("ai", content, payload.image_url || null, payload.audio_url || null);
  if (payload.current_affection !== undefined) {
    affectionText.textContent = Number(payload.current_affection).toFixed(1);
  }
  if (payload.relationship_stage) {
    relationshipText.textContent = payload.relationship_stage;
  }
  if (payload.ai_message_id) {
    state.lastUpdateMessageId = Math.max(state.lastUpdateMessageId || 0, payload.ai_message_id);
  }
  updateQueueDebug("connected", "idle");
  setStatus("Connected");
}

async function requestScenePhoto(scenario, photoMode = "normal") {
  if (!state.sessionId) {
    appendBubble("system", "Connect first before requesting a photo.");
    return;
  }

  try {
    const selectedEnvironment = privateEnvironmentSelect?.value || "";
    const payload = await fetchJson("/api/v1/chat/selfie", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: userIdInput.value.trim(),
        persona_id: state.personaId,
        scenario,
        photo_mode: photoMode,
        note: privateStyleSelect?.value || undefined,
        environment: photoMode === "r15" && selectedEnvironment ? selectedEnvironment : undefined,
      }),
    });
    displayAiMessage(payload);
  } catch (error) {
    appendBubble("system", `Photo request failed: ${error.message}`);
    setStatus("Error");
  }
}

async function sendProactiveStory() {
  if (!state.sessionId) {
    appendBubble("system", "Connect first before requesting a story.");
    return;
  }

  try {
    const payload = await fetchJson("/api/v1/chat/proactive", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: userIdInput.value.trim(),
        persona_id: state.personaId,
      }),
    });
    displayAiMessage(payload);
  } catch (error) {
    appendBubble("system", `Proactive request failed: ${error.message}`);
    setStatus("Error");
  }
}

async function applyDebugState() {
  const payload = {
    user_id: userIdInput.value.trim(),
    persona_id: state.personaId,
  };
  const affection = Number(testAffectionInput.value);
  if (!Number.isNaN(affection)) {
    payload.affection = Math.max(0, Math.min(100, affection));
  }
  if (testRelationshipSelect.value) {
    payload.relationship_stage = testRelationshipSelect.value;
  }

  try {
    const session = await fetchJson("/api/v1/session/debug/state", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    affectionText.textContent = Number(session.affection).toFixed(1);
    relationshipText.textContent = session.relationship_stage || "--";
    appendBubble("system", "Debug state applied.");
  } catch (error) {
    appendBubble("system", `Debug update failed: ${error.message}`);
  }
}

function startUpdatePolling() {
  stopUpdatePolling();
  pollUpdates().catch(() => {});
  state.updateTimer = setInterval(() => {
    pollUpdates().catch(() => {});
  }, state.updatesIntervalMs);
}

function stopUpdatePolling() {
  if (state.updateTimer) {
    clearInterval(state.updateTimer);
    state.updateTimer = null;
  }
}

async function pollUpdates() {
  if (!state.sessionId) {
    return;
  }
  const params = new URLSearchParams();
  if (state.lastUpdateMessageId) {
    params.append("since_id", String(state.lastUpdateMessageId));
  }
  const query = params.toString() ? `?${params}` : "";
  const updates = await fetchJson(`/api/v1/session/${state.sessionId}/updates${query}`);
  updates.forEach((msg) => {
    const content = msg.content || "";
    appendBubble("ai", content, msg.image_url || null, msg.audio_url || null);
    if (msg.affection_after !== undefined && msg.affection_after !== null) {
      affectionText.textContent = Number(msg.affection_after).toFixed(1);
    }
    if (msg.message_id) {
      state.lastUpdateMessageId = Math.max(state.lastUpdateMessageId || 0, msg.message_id);
    }
  });
  await pollTaskStatuses();
  await pollQueueStats();
}

async function pollTaskStatuses() {
  const taskIds = Object.keys(state.pendingTasks || {});
  if (!taskIds.length) {
    return;
  }

  const done = [];
  for (const taskId of taskIds) {
    try {
      const status = await fetchJson(`/api/v1/chat/tasks/${taskId}`);
      state.pendingTasks[taskId].status = status.status;
      if (status.status === "done") {
        done.push(taskId);
      } else if (status.status === "failed") {
        done.push(taskId);
        appendBubble("system", `Task ${taskId} failed: ${status.error || "unknown error"}`);
      }
    } catch (error) {
      appendBubble("system", `Task status failed: ${error.message}`);
    }
  }

  done.forEach((taskId) => {
    delete state.pendingTasks[taskId];
  });
}

async function pollQueueStats() {
  if (!state.sessionId) {
    return;
  }
  try {
    const stats = await fetchJson(`/api/v1/chat/queue/${state.sessionId}/stats`);
    updateQueueDebug(
      `pending:${stats.pending} running:${stats.running}`,
      `done:${stats.done} failed:${stats.failed}`,
    );
  } catch (error) {
    updateQueueDebug(`queued:${pendingTaskCount()}`, "stats-error");
  }
}

async function sendImageMessage() {
  if (!state.sessionId) {
    appendBubble("system", "Connect first before sending image.");
    return;
  }
  const file = imageUploadInput?.files?.[0];
  if (!file) {
    appendBubble("system", "Pick an image file first.");
    return;
  }
  const formData = new FormData();
  formData.append("user_id", userIdInput.value.trim());
  formData.append("persona_id", state.personaId);
  formData.append("text", messageInput.value.trim());
  formData.append("file", file);

  try {
    const payload = await fetchJson("/api/v1/chat/image", {
      method: "POST",
      body: formData,
    });
    appendBubble("user", messageInput.value.trim() || "[Image sent]");
    displayAiMessage(payload);
    messageInput.value = "";
    imageUploadInput.value = "";
  } catch (error) {
    appendBubble("system", `Image send failed: ${error.message}`);
  }
}

async function testVoicePreview() {
  if (!state.sessionId) {
    appendBubble("system", "Connect first before testing voice.");
    return;
  }
  const text = (voicePreviewInput?.value || "").trim() || "你好，这是语音测试。";
  try {
    const payload = await fetchJson("/api/v1/chat/voice-preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: userIdInput.value.trim(),
        persona_id: state.personaId,
        text,
      }),
    });
    if (voicePreviewPlayer) {
      voicePreviewPlayer.src = normalizeImageUrl(payload.audio_url);
      voicePreviewPlayer.play().catch(() => {});
    }
    appendBubble("system", "Voice preview generated.", null, payload.audio_url);
  } catch (error) {
    appendBubble("system", `Voice preview failed: ${error.message}`);
  }
}

function enqueueMessage(text) {
  appendBubble("user", text);
}

async function handleConnection() {
  try {
    const sessionId = await connectSession();
    await loadAndRenderHistory(sessionId);
    startUpdatePolling();
  } catch (error) {
    appendBubble("system", `Connect failed: ${error.message}`);
    setStatus("Error");
  }
}

connectBtn?.addEventListener("click", async () => {
  await handleConnection();
});

clearBtn?.addEventListener("click", () => {
  clearMessages();
  updateQueueDebug("empty", "idle");
});

composer?.addEventListener("submit", sendMessage);
messageInput?.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});

sceneButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    const isR15 = btn.dataset.r15 === "1";
    const photoMode = isR15 ? "r15" : "normal";
    requestScenePhoto(btn.dataset.scenario || "bathroom_selfie", photoMode);
  });
});

proactiveBtn?.addEventListener("click", sendProactiveStory);
applyStateBtn?.addEventListener("click", applyDebugState);
sendImageBtn?.addEventListener("click", sendImageMessage);
voicePreviewBtn?.addEventListener("click", testVoicePreview);
expandHistoryBtn?.addEventListener("click", () => {
  if (!state.historyMessages.length) {
    return;
  }
  state.historyVisibleCount = Math.min(
    state.historyMessages.length,
    state.historyVisibleCount + HISTORY_PAGE_SIZE,
  );
  renderVisibleHistory();
});

personaSelect?.addEventListener("change", () => {
  state.personaId = personaSelect.value;
  state.sessionId = null;
  state.connected = false;
  stopUpdatePolling();
  handleConnection();
});

async function bootstrap() {
  await loadConfig();
  applyUserId();
  try {
    await loadPersonas();
    await handleConnection();
  } catch (error) {
    appendBubble("system", `Startup failed: ${error.message}`);
    setStatus("Error");
  }
}

bootstrap();
