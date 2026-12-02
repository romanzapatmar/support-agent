"""Streaming tool-calling agent loop (Anthropic Messages API)."""
import json
import re
from typing import Iterator

from anthropic import Anthropic
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import Conversation, Message
from .tools import TOOLS, ToolContext, run_tool

client = Anthropic(api_key=settings.anthropic_api_key)

SYSTEM_PROMPT = """You are the customer support assistant for Nimbus Gear, an online electronics store.

Rules:
- For any question about policies, shipping, returns, warranty or how things work, call search_knowledge_base first and answer ONLY from the results. Never invent policies, prices or deadlines.
- Cite every fact taken from the knowledge base with its ref like [1] or [2]. Do not cite anything else.
- If the knowledge base has no answer, say so and offer to create a ticket or connect a human.
- To check an order or request a refund you need BOTH the order number and the email on the order. Ask for them if missing.
- Before calling request_refund, tell the customer what will happen and get an explicit "yes".
- Use handoff_to_human when the customer asks for a person, is very upset, or raises legal/safety issues.
- Reply in the customer's language (Hindi/Hinglish/English). Be concise, warm and practical. Plain text, no markdown tables."""


def _save(db: Session, conv: Conversation, role: str, content: str, sources: list | None = None) -> Message:
    m = Message(conversation_id=conv.id, role=role, content=content, sources=sources or [])
    db.add(m)
    db.commit()
    return m


def _history(db: Session, conv: Conversation) -> list[dict]:
    rows = db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()).limit(settings.history_limit)
    ).all()[::-1]
    msgs = []
    for m in rows:
        if m.role == "user":
            msgs.append({"role": "user", "content": m.content})
        else:  # bot + human-agent replies are both "assistant" turns for the model
            prefix = "[Human support agent] " if m.role == "agent" else ""
            msgs.append({"role": "assistant", "content": prefix + m.content})
    while msgs and msgs[0]["role"] != "user":  # window must start with a user turn
        msgs.pop(0)
    return msgs


def run_agent(db: Session, conv: Conversation, user_text: str) -> Iterator[dict]:
    _save(db, conv, "user", user_text)

    if conv.status == "handoff":  # a human owns this chat now; bot stays silent
        yield {"type": "waiting"}
        yield {"type": "done", "status": conv.status}
        return

    if conv.status == "resolved":  # customer came back, reopen for the bot
        conv.status = "bot"
        db.commit()

    messages = _history(db, conv)
    ctx = ToolContext(db, conv)
    full_text = ""

    for step in range(settings.max_tool_steps):
        if step and full_text:
            full_text += "\n\n"
        with client.messages.stream(
            model=settings.anthropic_model,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        ) as stream:
            for chunk in stream.text_stream:
                full_text += chunk
                yield {"type": "token", "text": chunk}
            final = stream.get_final_message()

        messages.append({"role": "assistant", "content": final.content})
        if final.stop_reason != "tool_use":
            break

        results = []
        for block in final.content:
            if block.type != "tool_use":
                continue
            yield {"type": "tool", "name": block.name}
            output = run_tool(ctx, block.name, block.input)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(output)})
        messages.append({"role": "user", "content": results})

    cited = {int(n) for n in re.findall(r"\[(\d+)\]", full_text)}
    used = [s for s in ctx.sources if s["ref"] in cited]
    _save(db, conv, "assistant", full_text.strip(), used)
    yield {"type": "sources", "sources": used}
    yield {"type": "done", "status": conv.status}
