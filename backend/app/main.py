import json
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import rag
from .agent import run_agent
from .config import settings
from .db import SessionLocal, init_db
from .models import Conversation, Message, Refund, Ticket


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Support Agent API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    with SessionLocal() as db:
        yield db


def require_admin(x_admin_key: str = Header(default="")):
    if not secrets.compare_digest(x_admin_key, settings.admin_key):
        raise HTTPException(401, "Invalid admin key")


def msg_out(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "sources": m.sources or [], "created_at": m.created_at.isoformat()}


def get_conv(db: Session, conv_id: str) -> Conversation:
    conv = db.get(Conversation, conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return conv


# ---------- Customer side ----------
class ChatIn(BaseModel):
    conversation_id: str
    message: str = Field(min_length=1, max_length=4000)


@app.post("/api/conversations")
def new_conversation(db: Session = Depends(get_db)):
    conv = Conversation()
    db.add(conv)
    db.commit()
    return {"id": conv.id}


@app.get("/api/conversations/{conv_id}/messages")
def messages(conv_id: str, after: int = 0, db: Session = Depends(get_db)):
    conv = get_conv(db, conv_id)
    rows = db.scalars(
        select(Message).where(Message.conversation_id == conv_id, Message.id > after).order_by(Message.id)
    ).all()
    return {"status": conv.status, "messages": [msg_out(m) for m in rows]}


@app.post("/api/chat")
def chat(body: ChatIn):
    with SessionLocal() as db:
        get_conv(db, body.conversation_id)  # 404 early, before streaming starts

    def stream():
        with SessionLocal() as db:  # own session: lives as long as the stream
            conv = db.get(Conversation, body.conversation_id)
            try:
                for event in run_agent(db, conv, body.message):
                    yield f"data: {json.dumps(event)}\n\n"
            except Exception as exc:
                yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


# ---------- Human agent side ----------
class ReplyIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


@app.get("/api/admin/conversations", dependencies=[Depends(require_admin)])
def admin_conversations(status: str = "handoff", db: Session = Depends(get_db)):
    q = select(Conversation).order_by(Conversation.updated_at.desc()).limit(50)
    if status != "all":
        q = q.where(Conversation.status == status)
    return [
        {"id": c.id, "status": c.status, "handoff_reason": c.handoff_reason, "updated_at": c.updated_at.isoformat()}
        for c in db.scalars(q)
    ]


@app.post("/api/admin/conversations/{conv_id}/reply", dependencies=[Depends(require_admin)])
def admin_reply(conv_id: str, body: ReplyIn, db: Session = Depends(get_db)):
    conv = get_conv(db, conv_id)
    m = Message(conversation_id=conv.id, role="agent", content=body.content)
    conv.status = "handoff"
    db.add(m)
    db.commit()
    return msg_out(m)


@app.post("/api/admin/conversations/{conv_id}/resolve", dependencies=[Depends(require_admin)])
def admin_resolve(conv_id: str, db: Session = Depends(get_db)):
    conv = get_conv(db, conv_id)
    conv.status = "resolved"
    db.commit()
    return {"status": conv.status}


@app.get("/api/admin/tickets", dependencies=[Depends(require_admin)])
def admin_tickets(db: Session = Depends(get_db)):
    rows = db.scalars(select(Ticket).order_by(Ticket.id.desc()).limit(100)).all()
    return [{"id": f"TCK-{t.id:05d}", "subject": t.subject, "priority": t.priority, "status": t.status} for t in rows]


@app.get("/api/admin/refunds", dependencies=[Depends(require_admin)])
def admin_refunds(db: Session = Depends(get_db)):
    rows = db.scalars(select(Refund).order_by(Refund.id.desc()).limit(100)).all()
    return [{"id": f"RFD-{r.id:05d}", "order": r.order_number, "amount": r.amount, "status": r.status} for r in rows]


@app.post("/api/admin/documents", dependencies=[Depends(require_admin)])
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db)):
    text = (await file.read()).decode("utf-8", errors="ignore")
    return {"source": file.filename, "chunks": rag.ingest_text(db, file.filename, text)}
