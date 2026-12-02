"""Ingest docs into pgvector and create demo orders.  Run:  python seed.py"""
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app import rag
from app.db import SessionLocal, init_db
from app.models import Order, utcnow

init_db()
with SessionLocal() as db:
    for path in sorted(Path(__file__).parent.joinpath("docs").glob("*.md")):
        n = rag.ingest_text(db, path.name, path.read_text(encoding="utf-8"))
        print(f"ingested {path.name}: {n} chunks")

    if not db.scalar(select(Order)):
        now = utcnow()
        db.add_all([
            Order(order_number="NG-1001", customer_email="demo@example.com", status="delivered",
                  items=["Nimbus Buds Pro"], total=4999.0, placed_at=now - timedelta(days=14),
                  delivered_at=now - timedelta(days=10), tracking_number="TRK-884201"),
            Order(order_number="NG-1002", customer_email="demo@example.com", status="shipped",
                  items=["Nimbus Charge 65W"], total=2499.0, placed_at=now - timedelta(days=3),
                  tracking_number="TRK-884377"),
            Order(order_number="NG-1003", customer_email="priya@example.com", status="processing",
                  items=["Nimbus Watch S2"], total=7999.0, placed_at=now - timedelta(days=1)),
            Order(order_number="NG-1004", customer_email="demo@example.com", status="delivered",
                  items=["Nimbus Speaker Mini"], total=3299.0, placed_at=now - timedelta(days=50),
                  delivered_at=now - timedelta(days=45), tracking_number="TRK-771902"),
        ])
        db.commit()
        print("seeded demo orders: NG-1001..1004 (demo@example.com)")
