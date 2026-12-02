import { useEffect, useRef, useState } from "react";
import { api, streamChat } from "./api.js";

const TOOL_LABELS = {
  search_knowledge_base: "Searching help center…",
  get_order_status: "Checking order status…",
  create_ticket: "Creating ticket…",
  request_refund: "Submitting refund request…",
  handoff_to_human: "Connecting you to a human agent…",
};

export default function Chat() {
  const [convId, setConvId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [status, setStatus] = useState("bot");
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [toolLabel, setToolLabel] = useState("");
  const bottomRef = useRef(null);

  const load = async (id) => {
    const data = await api(`/conversations/${id}/messages`);
    setMessages(data.messages);
    setStatus(data.status);
  };

  useEffect(() => {
    (async () => {
      let id = localStorage.getItem("sa_conv");
      try {
        if (id) await load(id);
        else throw new Error("none");
      } catch {
        id = (await api("/conversations", { method: "POST" })).id;
        localStorage.setItem("sa_conv", id);
        setMessages([]);
      }
      setConvId(id);
    })();
  }, []);

  // While a human owns the chat, poll for their replies
  useEffect(() => {
    if (!convId || status !== "handoff") return;
    const t = setInterval(() => load(convId), 3000);
    return () => clearInterval(t);
  }, [convId, status]);

  useEffect(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }), [messages, toolLabel]);

  const send = async () => {
    const text = input.trim();
    if (!text || busy || !convId) return;
    setInput("");
    setBusy(true);
    setMessages((m) => [...m, { id: `u${Date.now()}`, role: "user", content: text, sources: [] }, { id: "tmp", role: "assistant", content: "", sources: [] }]);
    const patchTmp = (fn) => setMessages((ms) => ms.map((x) => (x.id === "tmp" ? fn(x) : x)));
    try {
      await streamChat(convId, text, (ev) => {
        if (ev.type === "token") { setToolLabel(""); patchTmp((x) => ({ ...x, content: x.content + ev.text })); }
        else if (ev.type === "tool") setToolLabel(TOOL_LABELS[ev.name] || "Working…");
        else if (ev.type === "sources") patchTmp((x) => ({ ...x, sources: ev.sources }));
        else if (ev.type === "error") patchTmp((x) => ({ ...x, content: "Sorry, something went wrong. Please try again." }));
      });
    } catch {
      patchTmp((x) => ({ ...x, content: "Connection problem. Please try again." }));
    } finally {
      setToolLabel("");
      setBusy(false);
      await load(convId); // replace temp messages with saved ones (real ids, status)
    }
  };

  const newChat = async () => {
    const id = (await api("/conversations", { method: "POST" })).id;
    localStorage.setItem("sa_conv", id);
    setConvId(id); setMessages([]); setStatus("bot");
  };

  return (
    <div className="chat">
      <div className="chat-head">
        <span>Nimbus Gear Support {status === "handoff" && <b className="pill">Human agent</b>}</span>
        <button className="ghost" onClick={newChat}>New chat</button>
      </div>
      <div className="msgs">
        {messages.length === 0 && (
          <div className="hint">
            Try: “What is your refund policy?” · “Order NG-1001 ka status batao (demo@example.com)” · “Mujhe human agent se baat karni hai”
          </div>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.role}`}>
            {m.role === "agent" && <div className="who">Human agent</div>}
            <div className="bubble">{m.content || (busy && m.id === "tmp" ? "…" : "")}</div>
            {m.sources?.length > 0 && (
              <div className="sources">
                {m.sources.map((s) => (
                  <span key={s.ref} className="chip" title={s.snippet}>[{s.ref}] {s.source} · {s.title}</span>
                ))}
              </div>
            )}
          </div>
        ))}
        {toolLabel && <div className="tool">⚙ {toolLabel}</div>}
        {status === "handoff" && <div className="tool">A human agent has been notified and will reply here.</div>}
        <div ref={bottomRef} />
      </div>
      <div className="composer">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder="Type your message…"
          disabled={busy}
        />
        <button onClick={send} disabled={busy || !input.trim()}>Send</button>
      </div>
    </div>
  );
}
