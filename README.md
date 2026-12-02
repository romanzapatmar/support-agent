# Customer Support Agent (RAG + Tool Calling)

A support chatbot for a fictional store (Nimbus Gear). It answers from company docs using **RAG with citations**, and takes **actions through tools** (order status, tickets, refunds), with **streaming responses**, **conversation memory** and **human handoff**.

## Architecture

```
React (Vite)  --SSE-->  FastAPI  -->  Agent loop (Claude tool calling)
 chat + inbox                          |-- search_knowledge_base -> pgvector (cosine search)
                                       |-- get_order_status     -> orders table
                                       |-- create_ticket        -> tickets table
                                       |-- request_refund       -> eligibility rules + refunds table
                                       '-- handoff_to_human     -> conversation.status = handoff
PostgreSQL + pgvector: doc_chunks, orders, conversations, messages, tickets, refunds
```

## Features

| Feature | How it works |
|---|---|
| RAG | Markdown docs are chunked by heading, embedded locally (bge-small, 384-dim, no API cost) and stored in pgvector. Retrieval is exposed as a *tool*, so the model decides when to search (agentic RAG). |
| Citations | Each retrieved chunk gets a ref number; the model cites `[1]`. Only cited sources are saved and shown as chips in the UI. |
| Tool calling | Manual loop on the Anthropic Messages API: stream text, execute `tool_use` blocks, return `tool_result`, repeat (max 5 steps). |
| Safety rules in code | Order lookups need order number + matching email. Refunds are checked server-side (delivered, within 30 days, no duplicate), and the prompt requires explicit customer confirmation first. |
| Memory | Messages persist in Postgres; the last 20 are replayed to the model each turn. |
| Streaming | Server-Sent Events: `token`, `tool`, `sources`, `done` events. |
| Human handoff | The `handoff_to_human` tool flips the conversation to `handoff`; the bot goes quiet, a human replies from the Agent Inbox tab, the customer UI polls for the reply. |

## Setup (Windows PowerShell)

```powershell
docker compose up -d                      # Postgres + pgvector on localhost:5433

cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env                    # then set ANTHROPIC_API_KEY
python seed.py                            # ingest docs + demo orders
uvicorn app.main:app --reload             # http://localhost:8000/docs

# new terminal
cd frontend
npm install
npm run dev                               # http://localhost:5173
```

Port 5433 is used on purpose so it does not clash with a local MySQL/Postgres on 5432. No Docker? Use a hosted Postgres with pgvector (Neon / Supabase) and set `DATABASE_URL`.

## Demo script

1. `What is your refund policy?` -> answer with `[1]` citation chips.
2. `Order NG-1001 ka status batao, email demo@example.com` -> order status tool.
3. `I want a refund for NG-1001, the buds stopped working` -> asks for confirmation, then creates a refund.
4. `Refund for NG-1004` -> refused (outside the 30-day window).
5. `I want to talk to a human` -> handoff; open **Agent inbox** (admin key from `.env`), reply, resolve.
6. Add your own docs: `POST /api/admin/documents` (header `X-Admin-Key`) with a `.md` file.

## Resume bullets

- Built a RAG customer-support agent (FastAPI, PostgreSQL + pgvector, React) with cited answers, SSE streaming and persistent conversation memory.
- Implemented LLM tool calling for order lookup, ticketing and refunds with server-side validation (identity check, 30-day eligibility, duplicate prevention).
- Designed a human-handoff flow with an agent inbox, so the bot escalates on request, frustration or missing knowledge.

## Ideas to extend

- Evaluation set (question -> expected source) to measure retrieval hit rate.
- Hybrid search (pgvector + Postgres full-text) and a reranker.
- Prompt caching, rate limiting, and auth for real customers.
- Swap the loop for LangGraph if you want explicit graph state.
