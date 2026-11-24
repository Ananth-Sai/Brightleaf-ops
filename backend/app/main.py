import asyncio
import contextlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import _resolve_data_dir, _resolve_live_dir, router
from app.connector.ingestor import ingest_outbox_directory
from app.db import Base
from app.db.models import Transaction
from app.db.seed import load_master_data
from app.db.session import SessionLocal, engine


async def _watch_live_outbox_loop() -> None:
    """Continuously poll live_hub/outbox/ every 2 seconds and ingest newly arrived files."""
    live_outbox = _resolve_live_dir() / "outbox"
    while True:
        try:
            if live_outbox.exists():
                with SessionLocal() as db:
                    ingest_outbox_directory(db, live_outbox)
        except Exception:
            pass
        await asyncio.sleep(2.0)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialize schema, seed master CSVs, preload initial outbox data, and start watcher."""
    Base.metadata.create_all(engine)
    data_dir = _resolve_data_dir()
    with SessionLocal() as db:
        if data_dir.exists():
            load_master_data(db, data_dir)
            if db.query(Transaction).count() == 0:
                ingest_outbox_directory(db, data_dir / "outbox")

    watcher_task = asyncio.create_task(_watch_live_outbox_loop())
    try:
        yield
    finally:
        watcher_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher_task


app = FastAPI(
    title="Brightleaf Market Operations Platform",
    version="1.0.0",
    description="Multi-store retail operations, reconciliation, price management, and AI platform.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}
