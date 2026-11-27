from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app.config import settings
from app.routers import auth, sessions, interview

# no Alembic yet — this auto-creates tables on startup, fine for dev.
# swap to proper migrations before this touches a real production database.
Base.metadata.create_all(bind=engine)

app = FastAPI(title="AI Interview Coach API")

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

@app.get("/")
def root():
    return {"status": "ok"}
