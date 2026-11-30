"""FastAPI dependencies that tests override: AI clients and the clock."""

from datetime import UTC, datetime

from fastapi import Depends

from clinic_api.ai.gemini import GeminiClient
from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import Settings, get_settings
from clinic_api.dograh import DograhClient
from clinic_api.notify.sms import SmsSender, make_sender


def get_gemini(settings: Settings = Depends(get_settings)) -> GeminiClient:
    return GeminiClient(settings)


def get_sarvam(settings: Settings = Depends(get_settings)) -> SarvamClient:
    return SarvamClient(settings)


def get_now() -> datetime:
    return datetime.now(UTC)


def get_sms_sender(settings: Settings = Depends(get_settings)) -> SmsSender | None:
    return make_sender(settings)


def get_dograh(settings: Settings = Depends(get_settings)) -> DograhClient:
    return DograhClient(settings)
