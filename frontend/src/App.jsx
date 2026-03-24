import { useEffect, useMemo, useRef, useState } from "react";

function randomUserId() {
  return `guest_${Math.floor(Math.random() * 100000)}`;
}

async function fetchJson(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data?.detail || response.statusText;
    throw new Error(detail);
  }
  return data;
}

function Bubble({ role, content, imageUrl, audioUrl }) {
  return (
    <div className={`bubble ${role}`}>
      <div>{content}</div>
      {imageUrl ? <img src={imageUrl} alt="scene" loading="lazy" /> : null}
      {audioUrl ? <audio controls src={audioUrl} preload="none" /> : null}
    </div>
  );
}

export function AppShell() {
  const [config, setConfig] = useState({
    enforce_test_user_only: true,
    test_user_id: "test",
    app_default_user_id: "xiaowang",
    app_env: "dev",
  });
  const [personas, setPersonas] = useState([]);
  const [personaId, setPersonaId] = useState("");
  const [userId, setUserId] = useState(randomUserId());
  const [sessionId, setSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [selectedImage, setSelectedImage] = useState(null);
  const [error, setError] = useState("");
  const [pendingTasks, setPendingTasks] = useState({});
  const [lastAiMessageId, setLastAiMessageId] = useState(null);
  const containerRef = useRef(null);

  useEffect(() => {
    (async () => {
      const cfg = await fetchJson("/api/v1/config");
      setConfig(cfg);
      setUserId(cfg.app_default_user_id || "xiaowang");
      const list = await fetchJson("/api/v1/personas");
      setPersonas(list);
      if (list.length > 0) {
        setPersonaId(list[0].persona_id);
      }
    })().catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!containerRef.current) {
      return;
    }
    containerRef.current.scrollTop = containerRef.current.scrollHeight;
  }, [messages]);

  const canConnect = useMemo(() => !!personaId && !!userId, [personaId, userId]);

  async function connect() {
    if (!canConnect) {
      return;
    }
    setError("");
    const init = await fetchJson("/api/v1/session/init", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId.trim(), persona_id: personaId }),
    });
    setSessionId(init.id);
    const history = await fetchJson(`/api/v1/chat/history/${init.id}`);
    setMessages(history.map((m) => ({ role: m.role === "user" ? "user" : "ai", content: m.content || "", image_url: m.image_url || null, audio_url: m.audio_url || null })));
    setPendingTasks({});
    const maxAiMessageId = history.reduce((maxId, item) => {
      if (item.role !== "ai" || !item.message_id) {
        return maxId;
      }
      return Math.max(maxId, item.message_id);
    }, 0);
    setLastAiMessageId(maxAiMessageId || null);
  }

  async function send() {
    const text = input.trim();
    if (!text || !sessionId) {
      return;
    }
    setError("");
    setMessages((prev) => [...prev, { role: "user", content: text, image_url: null }]);
    setInput("");
    try {
      const receipt = await fetchJson("/api/v1/chat/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: userId.trim(),
          persona_id: personaId,
          message: text,
          source: "app_frontend",
        }),
      });
      setPendingTasks((prev) => ({
        ...prev,
        [receipt.task_id]: {
          status: receipt.status || "pending",
          created_at: receipt.queued_at,
          preview: text.slice(0, 80),
        },
      }));
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    if (!sessionId) {
      return undefined;
    }

    let disposed = false;

    async function pollUpdates() {
      const params = new URLSearchParams();
      if (lastAiMessageId) {
        params.append("since_id", String(lastAiMessageId));
      }
      const query = params.toString() ? `?${params.toString()}` : "";
      const updates = await fetchJson(`/api/v1/session/${sessionId}/updates${query}`);
      if (!updates?.length || disposed) {
        return;
      }
      setMessages((prev) => [
        ...prev,
        ...updates.map((m) => ({
          role: "ai",
          content: m.content || "",
          image_url: m.image_url || null,
          audio_url: m.audio_url || null,
        })),
      ]);
      const nextId = updates.reduce((maxId, item) => Math.max(maxId, item.message_id || 0), lastAiMessageId || 0);
      setLastAiMessageId(nextId || null);
    }

    async function pollTasks() {
      const ids = Object.keys(pendingTasks || {});
      if (!ids.length) {
        return;
      }
      const doneIds = [];
      for (const id of ids) {
        try {
          const status = await fetchJson(`/api/v1/chat/tasks/${id}`);
          if (status.status === "done") {
            doneIds.push(id);
          } else if (status.status === "failed") {
            doneIds.push(id);
            setMessages((prev) => [
              ...prev,
              { role: "ai", content: `[Task failed] ${status.error || "unknown error"}`, image_url: null },
            ]);
          } else {
            setPendingTasks((prev) => ({
              ...prev,
              [id]: {
                ...(prev[id] || {}),
                status: status.status,
              },
            }));
          }
        } catch (err) {
          setError(err.message);
        }
      }
      if (doneIds.length) {
        setPendingTasks((prev) => {
          const next = { ...prev };
          doneIds.forEach((id) => {
            delete next[id];
          });
          return next;
        });
      }
    }

    const timer = setInterval(() => {
      pollUpdates().catch(() => {});
      pollTasks().catch(() => {});
    }, 1000);
    pollUpdates().catch(() => {});
    pollTasks().catch(() => {});
    return () => {
      disposed = true;
      clearInterval(timer);
    };
  }, [sessionId, lastAiMessageId, pendingTasks]);

  async function sendImage() {
    if (!sessionId || !selectedImage) {
      return;
    }
    setError("");
    const formData = new FormData();
    formData.append("user_id", userId.trim());
    formData.append("persona_id", personaId);
    formData.append("text", input.trim());
    formData.append("file", selectedImage);
    setMessages((prev) => [
      ...prev,
      {
        role: "user",
        content: input.trim() || "[Image sent]",
        image_url: URL.createObjectURL(selectedImage),
        audio_url: null,
      },
    ]);
    setInput("");
    setSelectedImage(null);

    try {
      const payload = await fetchJson("/api/v1/chat/image", {
        method: "POST",
        body: formData,
      });
      setMessages((prev) => [
        ...prev,
        {
          role: "ai",
          content: payload.content || "",
          image_url: payload.image_url || null,
          audio_url: payload.audio_url || null,
        },
      ]);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="app-layout">
      <header>
        <h1>Project Eve</h1>
        <div className="env-badge">env: {config.app_env} | queue: {Object.keys(pendingTasks).length}</div>
      </header>

      <div className="controls">
        <select value={personaId} onChange={(e) => setPersonaId(e.target.value)}>
          {personas.map((p) => (
            <option key={p.persona_id} value={p.persona_id}>
              {p.name}
            </option>
          ))}
        </select>
        <input
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          disabled={config.enforce_test_user_only}
          placeholder="User ID"
        />
        <button onClick={connect} disabled={!canConnect}>
          {sessionId ? "Reconnect" : "Connect"}
        </button>
        <a href="/debug" target="_blank" rel="noreferrer">
          Debug UI
        </a>
      </div>

      <main className="chat-panel" ref={containerRef}>
        {messages.length === 0 ? <div className="empty">Start a conversation.</div> : null}
        {messages.map((m, idx) => (
          <Bubble key={`${m.role}-${idx}`} role={m.role} content={m.content} imageUrl={m.image_url} audioUrl={m.audio_url} />
        ))}
      </main>

      <footer className="composer">
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={sessionId ? "Type a message..." : "Connect first..."}
          disabled={!sessionId}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={(e) => setSelectedImage(e.target.files?.[0] || null)}
          disabled={!sessionId}
        />
        <button onClick={send} disabled={!sessionId || !input.trim()}>
          Send
        </button>
        <button onClick={sendImage} disabled={!sessionId || !selectedImage}>
          Send Image
        </button>
      </footer>

      {error ? <div className="error">{error}</div> : null}
    </div>
  );
}
