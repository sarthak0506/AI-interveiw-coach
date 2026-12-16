from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """
    Central app config. Values come from environment variables (or a .env
    file in local dev). Never hardcode secrets here.
    """

    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/interview_coach"
    jwt_secret: str = "change-me-in-.env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 12  # 12 hours
    invite_validity_days: int = 30

    llm_api_key: str = ""
    llm_model: str = "gemini-3.8-flash"
    llm_timeout_seconds: float = 25.0
    fallback_api_key: str = ""
    fallback_model: str = "openai/gpt-oss-20b"
    # Groq credential used by speech-to-text, not by the LLM fallback.
    groq_api_key: str = ""
    stt_mode: Literal["groq", "local"] = "local"
    whisper_endpoint: str = "http://127.0.0.1:8002"
    seamless_endpoint: str = "http://127.0.0.1:8003"
    sarvam_api_key: str = ""
    live_speech_mode: Literal["local", "sarvam"] = "local"
    sarvam_stt_model: str = "saaras:v3"
    sarvam_stt_language: str = "unknown"
    sarvam_model: str = "bulbul:v3"
    sarvam_speaker: str = "shubh"
    sarvam_target_language: str = "en-IN"
    supertonic_endpoint: str = "http://127.0.0.1:7788"
    supertonic_voice: str = "F3"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model: str = "eleven_turbo_v2_5"
    daily_api_key: str = ""
    local_models_dir: str = "models"
    local_stt_model: str = "small"
    local_stt_language: str = "en"
    local_tts_voice: str = "en_US-lessac-medium"
    local_speech_threads: int = 2
    vision_models_dir: str = "models/vision"

    # Live interview room
    live_rejoin_seconds: int = 120
    live_seconds_per_question: int = 240
    live_max_seconds: int = 1800
    live_idle_seconds: float = 10.0
    live_answer_pause_seconds: float = 1.2
    live_max_idle_checkins: int = 2
    live_min_follow_ups: int = 1
    live_max_follow_ups: int = 2
    live_vision_fps: float = 2.0
    live_vision_fps_fallback: float = 1.0
    live_stun_server: str = "stun:stun.l.google.com:19302"
    live_phone_conf: float = 0.3
    live_person_conf: float = 0.45
    live_multi_people_seconds: float = 2.0
    live_no_face_seconds: float = 3.0
    live_look_away_seconds: float = 3.0
    live_episode_end_seconds: float = 2.0
    live_yaw_degrees: float = 25.0
    live_pitch_degrees: float = 20.0
    live_gaze_blendshape: float = 0.55
    live_nudge_cooldown_seconds: float = 60.0
    api_port: int = 8001
    frontend_port: int = 5174

    # Optional Power BI Embedded (app-owns-data) configuration.
    powerbi_tenant_id: str = ""
    powerbi_client_id: str = ""
    powerbi_client_secret: str = ""
    powerbi_workspace_id: str = ""
    powerbi_report_id: str = ""
    powerbi_rls_role: str = "StudentAccess"


    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")


settings = Settings()
