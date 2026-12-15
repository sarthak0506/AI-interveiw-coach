# Local configuration

Put provider keys in `backend/.env`. Its tracked template is `backend/.env.example`.
Keep provider keys out of frontend environment files, since Vite exposes
`VITE_` variables to the browser.

| Variable | Used for | Official dashboard |
| --- | --- | --- |
| `LLM_API_KEY` | Gemini document analysis, questions, live responses and coaching | [Google AI Studio](https://aistudio.google.com/api-keys) |
| `SARVAM_API_KEY` | Optional cloud speech recognition and playback for live interviews | [Sarvam AI](https://dashboard.sarvam.ai/) |
| `GROQ_API_KEY` | Optional Groq transcription for the legacy HTTP speech endpoint | [GroqCloud](https://console.groq.com/keys) |
| `DAILY_API_KEY` | Optional Daily room helper; localhost live interviews use WebRTC directly | [Daily dashboard](https://dashboard.daily.co/) |
| `FALLBACK_API_KEY` | Optional Groq fallback for Gemini question generation, coaching, and live responses | [GroqCloud](https://console.groq.com/keys) |
| `ELEVENLABS_API_KEY` | Optional ElevenLabs voice for the legacy HTTP speech endpoint, with `ELEVENLABS_VOICE_ID` | [ElevenLabs](https://elevenlabs.io/app/settings/api-keys) |

Only `LLM_API_KEY` is required for AI-generated questions and live interviewer
responses. The app downloads local Whisper and Piper models for voice fallback,
so `SARVAM_API_KEY` is optional. Restart the API after changing keys. Set
`STT_MODE=local` to use the session-selected Whisper or Seamless endpoint. Their
servers and the optional Supertonic server are external to this repository.

`config/keys/` is ignored by Git and can hold local credential files if needed.
The application reads provider keys from `backend/.env` or process variables.
