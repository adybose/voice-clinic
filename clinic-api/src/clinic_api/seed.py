"""Seed and reset demo data. Run with `uv run python -m clinic_api.seed`."""

import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, func
from sqlmodel import Session, SQLModel, select

from clinic_api import models  # noqa: F401  registers the tables
from clinic_api.auth import hash_password
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_engine
from clinic_api.models import DepartmentRow, Department, Doctor, Slot

# (name, department, interpreter language, name in Devanagari, name in Odia script, spoken languages)
# Gender (for the interpreter voice) is in DOCTOR_GENDER.
DOCTORS = [
    ("Dr. Ananya Rao", Department.GENERAL_MEDICINE, "en-IN", "अनन्या राव", "ଅନନ୍ୟା ରାଓ", ["English", "Hindi"]),
    ("Dr. Suresh Gowda", Department.GENERAL_MEDICINE, "kn-IN", "सुरेश गौड़ा", "ସୁରେଶ ଗୌଡା", ["Kannada", "English"]),
    ("Dr. Meera Iyer", Department.PAEDIATRICS, "en-IN", "मीरा अय्यर", "ମୀରା ଆୟାର", ["English", "Tamil"]),
    ("Dr. Kavita Patnaik", Department.GYNAECOLOGY, "en-IN", "कविता पटनायक", "କବିତା ପଟ୍ଟନାୟକ", ["English"]),
    ("Dr. Rahul Hegde", Department.ORTHOPAEDICS, "kn-IN", "राहुल हेगड़े", "ରାହୁଲ ହେଗଡେ", ["Kannada", "English"]),
    ("Dr. Farah Khan", Department.DERMATOLOGY, "en-IN", "फ़राह ख़ान", "ଫରାହ ଖାନ", ["English", "Urdu"]),
    ("Dr. Vikram Shetty", Department.ENT, "en-IN", "विक्रम शेट्टी", "ବିକ୍ରମ ଶେଟ୍ଟି", ["English", "Kannada"]),
]

DOCTOR_GENDER = {
    "Dr. Ananya Rao": "female", "Dr. Suresh Gowda": "male", "Dr. Meera Iyer": "female", "Dr. Kavita Patnaik": "female",
    "Dr. Rahul Hegde": "male", "Dr. Farah Khan": "female", "Dr. Vikram Shetty": "male",
}


def doctor_profile(index: int, name: str, settings: Settings) -> dict:
    """Demo login and contact details. The `.example` domain is reserved, and the
    mobiles are display-only: nothing ever dials or texts them."""
    first, last = name.removeprefix("Dr. ").lower().split()[:2]
    slug = re.sub(r"[^a-z0-9]+", "", (settings.hospital_name or "clinic").lower()) or "clinic"
    return {"email": f"{first}.{last}@{slug}.example", "mobile": f"+91 90000 0000{index + 1}",
            "gender": DOCTOR_GENDER.get(name)}


def demo_password_hash(settings: Settings) -> str:
    if not settings.doctor_demo_password:
        raise RuntimeError("DOCTOR_DEMO_PASSWORD is not set in .env (see .env.example)")
    return hash_password(settings.doctor_demo_password)
SLOT_MINUTES = 15
DAY_START = time(9, 0)
DAY_END = time(13, 0)
DAYS = 3


def slot_starts(day: date, tz: ZoneInfo) -> list[datetime]:
    """Slot start times for one day, in UTC."""
    start = datetime.combine(day, DAY_START, tzinfo=tz)
    end = datetime.combine(day, DAY_END, tzinfo=tz)
    starts = []
    while start < end:
        starts.append(start.astimezone(UTC))
        start += timedelta(minutes=SLOT_MINUTES)
    return starts


def delete_audio(settings: Settings) -> int:
    audio_dir = settings.audio_dir
    audio_dir.mkdir(parents=True, exist_ok=True)
    removed = 0
    for path in sorted(audio_dir.rglob("*"), reverse=True):
        if path.is_file() or path.is_symlink():
            path.unlink()
            removed += 1
        elif path.is_dir():
            path.rmdir()
    return removed


def reset_and_seed(engine: Engine, settings: Settings, today: date | None = None) -> dict[str, int]:
    """Drop and recreate every table, insert demo data, delete stored audio."""
    tz = ZoneInfo(settings.demo_timezone)
    today = today or datetime.now(tz).date()

    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    audio_removed = delete_audio(settings)

    password_hash = demo_password_hash(settings)  # one scrypt run per reset (demo: same password)
    with Session(engine) as session:
        session.add_all(DepartmentRow(name=d.value) for d in Department)
        doctors = [
            Doctor(
                name=n, department=d.value, language=lang, name_hi=hi, name_od=od, languages=langs,
                password_hash=password_hash, **doctor_profile(i, n, settings),
            )
            for i, (n, d, lang, hi, od, langs) in enumerate(DOCTORS)
        ]
        session.add_all(doctors)
        session.flush()
        for offset in range(DAYS):
            for start in slot_starts(today + timedelta(days=offset), tz):
                session.add_all(Slot(doctor_id=doc.id, start_at=start) for doc in doctors)
        session.commit()

        def count(model) -> int:
            return session.exec(select(func.count()).select_from(model)).one()

        return {
            "departments": count(DepartmentRow),
            "doctors": count(Doctor),
            "slots": count(Slot),
            "audio_files_removed": audio_removed,
        }


def main() -> None:
    counts = reset_and_seed(get_engine(), get_settings())
    print(", ".join(f"{k}: {v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
