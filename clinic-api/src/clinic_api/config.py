"""Settings from the repo-root `.env` (never committed). Values already in the
process environment win, so tests and scripts can override any setting."""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[3]


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name, "").strip()
    return value or default


class Settings(BaseModel):
    # AI
    sarvam_api_key: str = ""
    gemini_api_key: str = ""
    gemini_live_model: str = ""
    gemini_live_fallback_model: str = ""
    gemini_live_thinking_level: str = ""
    gemini_model: str = ""
    gemini_fallback_model: str = ""
    gemini_api_base: str = "https://generativelanguage.googleapis.com/v1beta"
    # Blank Sarvam model/speaker settings are left out of requests, so Sarvam's defaults apply.
    sarvam_api_base: str = "https://api.sarvam.ai"
    sarvam_translate_model: str = ""
    sarvam_tts_model: str = ""
    sarvam_tts_speaker: str = ""
    sarvam_stt_model: str = ""

    # Telephony
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""

    # Dograh (outbound reply calls, T7.3)
    dograh_api_url: str = "http://localhost:8000"
    dograh_api_key: str = ""
    dograh_reply_agent_hi: str = ""  # Agent UUID of the clinic-reply agent (Hindi)
    dograh_reply_agent_od: str = ""  # Agent UUID of the clinic-reply-odia agent
    reply_sms_fallback_secs: float = 180  # SMS the reply if the call has not reported back by then

    # Clinic API and doctor app
    clinic_api_port: int = 8100
    doctor_app_public_url: str = ""
    clinic_db_path: Path = REPO_ROOT / "data" / "clinic.db"
    audio_dir: Path = REPO_ROOT / "data" / "audio"

    # Interpreter (M5)
    interpreter_vad_stop_secs: float = 0.6  # silence that ends an utterance (T5.4: 0.6 measured best)
    interpreter_hold_secs: float = 2.5  # how long an unfinished sentence waits to be joined with the next words
    interpreter_stt_model: str = ""  # blank = Pipecat's default streaming model (saaras:v4)
    webrtc_ice_servers: str = ""  # comma-separated STUN/TURN URLs; blank works on the same Wi-Fi
    interpreter_voice_female: str = ""  # Sarvam bulbul voice for women's words; blank = Sarvam default
    interpreter_voice_male: str = ""  # Sarvam bulbul voice for men's words; blank = Sarvam default

    # Demo
    doctor_demo_password: str = ""  # one password for every seeded doctor (provider login)
    hospital_name: str = ""
    # Hospital name in the patient scripts (SMS, read-back); blank = HOSPITAL_NAME.
    hospital_name_hi: str = ""
    hospital_name_od: str = ""
    demo_timezone: str = "Asia/Kolkata"

    def hospital_name_for(self, lang: str) -> str:
        local = {"hi-IN": self.hospital_name_hi, "od-IN": self.hospital_name_od}.get(lang, "")
        return local or self.hospital_name

    @classmethod
    def from_env(cls) -> "Settings":
        fields = {name: _env(name.upper()) for name in cls.model_fields}
        # Drop blanks so the field defaults apply.
        return cls(**{k: v for k, v in fields.items() if v != ""})


@lru_cache
def get_settings() -> Settings:
    load_dotenv(REPO_ROOT / ".env", override=False)
    return Settings.from_env()
