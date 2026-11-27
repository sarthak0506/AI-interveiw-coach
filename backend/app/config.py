from pydantic_settings import BaseSettings, SettingsConfigDict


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
    whisper_endpoint: str = "http://127.0.0.1:8002"
    seamless_endpoint: str = "http://127.0.0.1:8003"
    sarvam_api_key: str = ""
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
    api_port: int = 8001
    frontend_port: int = 5174


    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
