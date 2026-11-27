import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app.config import settings
from app.database import SessionLocal
from app.live.bot import save, schedule_scoring
from app.live.state import end_orphaned_rows, end_state, expired_states
from app.routers import auth, interview, live, sessions

# no Alembic yet — this auto-creates tables on startup, fine for dev.
# swap to proper migrations before this touches a real production database.
Base.metadata.create_all(bind=engine)



async def _reap_expired_rejoins() -> None:
    """End interviews whose 2-minute rejoin window has passed, then score them."""
    while True:
        await asyncio.sleep(5)
        now = time.monotonic()
        for state in expired_states(now):
            end_state(state, "disconnected", now)
            await asyncio.to_thread(save, state)
            schedule_scoring(state.attempt_id)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = SessionLocal()
    try:
        orphaned = end_orphaned_rows(db)
    finally:
        db.close()
    for attempt_id in orphaned:
        schedule_scoring(attempt_id)
    reaper = asyncio.create_task(_reap_expired_rejoins())
    yield
    reaper.cancel()
    await live.request_handler.close()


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

@app.get("/")
def root():
    return {"status": "ok"}
