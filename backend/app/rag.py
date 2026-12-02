import re
from functools import lru_cache

from fastembed import TextEmbedding
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import settings
from .models import DocChunk


@lru_cache(maxsize=1)
def _model() -> TextEmbedding:
    return TextEmbedding(settings.embedding_model)


def embed(texts: list[str]) -> list[list[float]]:
    return [v.tolist() for v in _model().embed(texts)]


def chunk_markdown(text: str, max_chars: int = 1000) -> list[tuple[str, str]]:
    """Split by markdown headings, then by paragraphs. Returns (title, content)."""
    chunks: list[tuple[str, str]] = []
    for section in re.split(r"\n(?=#{1,3} )", text):
        section = section.strip()
        if not section:
            continue
        head, _, body = section.partition("\n")
        title, body = head.lstrip("# ").strip(), body.strip()
        if not body:
            continue
        buf = ""
        for para in re.split(r"\n\s*\n", body):
            if buf and len(buf) + len(para) > max_chars:
                chunks.append((title, f"{title}\n{buf}"))
                buf = ""
            buf = f"{buf}\n\n{para}".strip()
        if buf:
            chunks.append((title, f"{title}\n{buf}"))
    return chunks


def ingest_text(db: Session, source: str, text: str) -> int:
    chunks = chunk_markdown(text)
    db.execute(delete(DocChunk).where(DocChunk.source == source))
    if chunks:
        vectors = embed([c for _, c in chunks])
        db.add_all(
            DocChunk(source=source, title=t, content=c, embedding=v)
            for (t, c), v in zip(chunks, vectors)
        )
    db.commit()
    return len(chunks)


def search(db: Session, query: str) -> list[tuple[DocChunk, float]]:
    qv = embed([query])[0]
    dist = DocChunk.embedding.cosine_distance(qv).label("dist")
    rows = db.execute(select(DocChunk, dist).order_by(dist).limit(settings.top_k)).all()
    return [(c, 1 - d) for c, d in rows if 1 - d >= settings.min_score]
