import { useState } from "react";
import Chat from "./Chat.jsx";
import Inbox from "./Inbox.jsx";

export default function App() {
  const [tab, setTab] = useState("chat");
  return (
    <div className="app">
      <nav>
        <button className={tab === "chat" ? "on" : ""} onClick={() => setTab("chat")}>Customer chat</button>
        <button className={tab === "inbox" ? "on" : ""} onClick={() => setTab("inbox")}>Agent inbox</button>
      </nav>
      {tab === "chat" ? <Chat /> : <Inbox />}
    </div>
  );
}
