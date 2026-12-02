"""Tools the agent can call. Each tool validates input and returns a JSON-able dict."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import rag
from .models import Conversation, Order, Refund, Ticket, utcnow

REFUND_WINDOW_DAYS = 30

TOOLS = [
    {
        "name": "search_knowledge_base",
        "description": (
            "Search the company help center (FAQ, shipping, returns/refund policy, warranty, support hours). "
            "Use for ANY question about policies or how things work. Write the query in English, "
            "even if the customer wrote in another language."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Search query in English"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_order_status",
        "description": "Look up an order's status and tracking. Requires BOTH order number and the email used on the order.",
        "input_schema": {
            "type": "object",
            "properties": {"order_number": {"type": "string"}, "email": {"type": "string"}},
            "required": ["order_number", "email"],
        },
    },
    {
        "name": "create_ticket",
        "description": "Create a support ticket for issues you cannot resolve directly (damaged item, billing problem, bug).",
        "input_schema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string"},
                "description": {"type": "string", "description": "Full context so an agent needs no follow-up questions"},
                "priority": {"type": "string", "enum": ["low", "normal", "high"]},
            },
            "required": ["subject", "description"],
        },
    },
    {
        "name": "request_refund",
        "description": (
            "Submit a refund request for a delivered order. Only call AFTER the customer has explicitly confirmed "
            "they want the refund. Eligibility is checked automatically."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_number": {"type": "string"},
                "email": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["order_number", "email", "reason"],
        },
    },
    {
        "name": "handoff_to_human",
        "description": (
            "Transfer the conversation to a human agent. Use when the customer asks for a human, is very upset, "
            "raises legal/safety issues, or you cannot solve the problem after trying."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "summary": {"type": "string", "description": "2-3 line summary for the human agent"},
            },
            "required": ["reason", "summary"],
        },
    },
]


class ToolContext:
    def __init__(self, db: Session, conv: Conversation):
        self.db = db
        self.conv = conv
        self.sources: list[dict] = []  # citation registry for this turn


def _find_order(db: Session, order_number: str, email: str) -> Order | None:
    order = db.scalar(select(Order).where(Order.order_number == order_number.strip().upper()))
    if order and order.customer_email.lower() == email.strip().lower():
        return order
    return None  # same answer for "wrong number" and "wrong email" -> no data leak


def _search(ctx: ToolContext, query: str) -> dict:
    hits = rag.search(ctx.db, query)
    results = []
    for chunk, score in hits:
        ref = len(ctx.sources) + 1
        ctx.sources.append({"ref": ref, "source": chunk.source, "title": chunk.title, "snippet": chunk.content[:240]})
        results.append({"ref": ref, "title": chunk.title, "content": chunk.content, "score": round(score, 3)})
    if not results:
        return {"results": [], "note": "Nothing relevant found. Do not guess; offer a ticket or human handoff."}
    return {"results": results}


def _order_status(ctx: ToolContext, order_number: str, email: str) -> dict:
    order = _find_order(ctx.db, order_number, email)
    if not order:
        return {"error": "No order found for that order number and email."}
    return {
        "order_number": order.order_number,
        "status": order.status,
        "items": order.items,
        "total": order.total,
        "placed_at": order.placed_at.date().isoformat(),
        "delivered_at": order.delivered_at.date().isoformat() if order.delivered_at else None,
        "tracking_number": order.tracking_number,
    }


def _ticket(ctx: ToolContext, subject: str, description: str, priority: str = "normal") -> dict:
    t = Ticket(conversation_id=ctx.conv.id, subject=subject[:200], description=description, priority=priority)
    ctx.db.add(t)
    ctx.db.commit()
    return {"ticket_id": f"TCK-{t.id:05d}", "status": "open"}


def _refund(ctx: ToolContext, order_number: str, email: str, reason: str) -> dict:
    order = _find_order(ctx.db, order_number, email)
    if not order:
        return {"error": "No order found for that order number and email."}
    if order.status != "delivered" or not order.delivered_at:
        return {"eligible": False, "reason": f"Order is '{order.status}', refunds apply only to delivered orders."}
    if utcnow() - order.delivered_at > timedelta(days=REFUND_WINDOW_DAYS):
        return {"eligible": False, "reason": f"Outside the {REFUND_WINDOW_DAYS}-day refund window."}
    if ctx.db.scalar(select(Refund).where(Refund.order_number == order.order_number)):
        return {"eligible": False, "reason": "A refund request already exists for this order."}
    r = Refund(order_number=order.order_number, conversation_id=ctx.conv.id, reason=reason, amount=order.total)
    ctx.db.add(r)
    ctx.db.commit()
    return {"eligible": True, "refund_id": f"RFD-{r.id:05d}", "amount": order.total, "status": "pending_review"}


def _handoff(ctx: ToolContext, reason: str, summary: str) -> dict:
    ctx.conv.status = "handoff"
    ctx.conv.handoff_reason = f"{reason}\n\n{summary}"
    ctx.db.commit()
    return {"status": "handoff_requested"}


def run_tool(ctx: ToolContext, name: str, args: dict) -> dict:
    try:
        if name == "search_knowledge_base":
            return _search(ctx, args["query"])
        if name == "get_order_status":
            return _order_status(ctx, args["order_number"], args["email"])
        if name == "create_ticket":
            return _ticket(ctx, args["subject"], args["description"], args.get("priority", "normal"))
        if name == "request_refund":
            return _refund(ctx, args["order_number"], args["email"], args["reason"])
        if name == "handoff_to_human":
            return _handoff(ctx, args["reason"], args["summary"])
        return {"error": f"Unknown tool {name}"}
    except Exception as exc:  # tool errors go back to the model, not the user
        ctx.db.rollback()
        return {"error": f"Tool failed: {exc}"}
