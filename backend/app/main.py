import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app.config import settings
from app.database import SessionLocal
from app.live.bot import reap_expired, schedule_scoring
from app.live.scoring import stuck_attempt_ids
from app.live.state import end_orphaned_rows
from app.agents.local_speech import piper_path, piper_voice, whisper_model, whisper_path
from app.routers import analytics, auth, interview, live, sessions

# no Alembic yet — this auto-creates tables on startup, fine for dev.
# swap to proper migrations before this touches a real production database.
Base.metadata.create_all(bind=engine)



async def _reap_expired_rejoins() -> None:
    """End interviews whose 2-minute rejoin window has passed, then score them."""
    while True:
        await asyncio.sleep(5)
        try:
            await reap_expired(time.monotonic())
        except Exception:
            logger.exception("Live interview reaper iteration failed")


async def _warm_local_speech_models() -> None:
    """Load local models before the first live call, not during its join timeout."""
    warmups = []
    if whisper_path().is_file():
        warmups.append(("Whisper", asyncio.to_thread(whisper_model)))
    if piper_path().is_file():
        warmups.append(("Piper", asyncio.to_thread(piper_voice)))
    if not warmups:
        return

    logger.info("Warming local interview speech models before accepting calls")
    results = await asyncio.gather(*(task for _, task in warmups), return_exceptions=True)
    for (name, _), result in zip(warmups, results):
        if isinstance(result, Exception):
            logger.warning("Could not warm local %s model; it will load when needed (%s)", name, type(result).__name__)
        else:
            logger.info("Local %s model is ready", name)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = SessionLocal()
    try:
        orphaned = end_orphaned_rows(db)
        orphaned = list(dict.fromkeys([*orphaned, *stuck_attempt_ids(db)]))
    finally:
        db.close()
    for attempt_id in orphaned:
        schedule_scoring(attempt_id)
    await _warm_local_speech_models()
    reaper = asyncio.create_task(_reap_expired_rejoins())
    yield
    reaper.cancel()
    await live.request_handler.close()


logger = logging.getLogger(__name__)
app = FastAPI(title="AI Interview Coach API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list({"http://localhost:5173", "http://localhost:5174",
                        f"http://localhost:{settings.frontend_port}",
                        f"http://127.0.0.1:{settings.frontend_port}"}),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(sessions.router)
app.include_router(interview.router)
app.include_router(live.router)
app.include_router(analytics.router)

@app.get("/")
def root():
    return {"status": "ok"}
