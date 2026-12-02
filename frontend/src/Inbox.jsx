import { useEffect, useState } from "react";
import { api } from "./api.js";

export default function Inbox() {
  const [key, setKey] = useState(sessionStorage.getItem("sa_admin") || "");
  const [convs, setConvs] = useState([]);
  const [active, setActive] = useState(null);
  const [messages, setMessages] = useState([]);
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");

  const loadList = async () => {
    try {
      setConvs(await api("/admin/conversations?status=handoff", { adminKey: key }));
      setError("");
    } catch { setError("Could not load. Check the admin key."); }
  };
  const loadMsgs = async (id) => setMessages((await api(`/conversations/${id}/messages`)).messages);

  useEffect(() => {
    if (!key) return;
    sessionStorage.setItem("sa_admin", key);
    loadList();
    const t = setInterval(() => { loadList(); if (active) loadMsgs(active.id); }, 4000);
    return () => clearInterval(t);
  }, [key, active?.id]);

  const open = async (c) => { setActive(c); await loadMsgs(c.id); };
  const send = async () => {
    if (!reply.trim()) return;
    await api(`/admin/conversations/${active.id}/reply`, { method: "POST", body: { content: reply }, adminKey: key });
    setReply(""); loadMsgs(active.id);
  };
  const resolve = async () => {
    await api(`/admin/conversations/${active.id}/resolve`, { method: "POST", adminKey: key });
    setActive(null); setMessages([]); loadList();
  };

  if (!key) {
    return (
      <div className="login">
        <p>Enter admin key (ADMIN_KEY in backend/.env)</p>
        <input type="password" onKeyDown={(e) => e.key === "Enter" && setKey(e.target.value)} placeholder="Admin key + Enter" />
      </div>
    );
  }

  return (
    <div className="inbox">
      <aside>
        <h3>Waiting for a human</h3>
        {error && <p className="err">{error}</p>}
        {convs.length === 0 && <p className="muted">No handoffs right now.</p>}
        {convs.map((c) => (
          <button key={c.id} className={`conv ${active?.id === c.id ? "on" : ""}`} onClick={() => open(c)}>
            <b>{c.id.slice(0, 8)}</b>
            <span>{(c.handoff_reason || "").split("\n")[0]}</span>
          </button>
        ))}
      </aside>
      <section>
        {!active ? <p className="muted">Select a conversation.</p> : (
          <>
            <div className="reason"><b>Handoff summary</b><pre>{active.handoff_reason}</pre></div>
            <div className="msgs">
              {messages.map((m) => (
                <div key={m.id} className={`msg ${m.role === "user" ? "user" : "assistant"}`}>
                  <div className="who">{m.role}</div>
                  <div className="bubble">{m.content}</div>
                </div>
              ))}
            </div>
            <div className="composer">
              <input value={reply} onChange={(e) => setReply(e.target.value)} onKeyDown={(e) => e.key === "Enter" && send()} placeholder="Reply as human agent…" />
              <button onClick={send}>Reply</button>
              <button className="ghost" onClick={resolve}>Resolve</button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
