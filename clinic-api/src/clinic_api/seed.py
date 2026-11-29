"""Seed and reset demo data. Run with `uv run python -m clinic_api.seed`."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, func
from sqlmodel import Session, SQLModel, select

from clinic_api import models  # noqa: F401  registers the tables
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_engine
from clinic_api.models import DepartmentRow, Department, Doctor, Slot

# (name, department, doctor language, name in Devanagari, name in Odia script)
DOCTORS = [
    ("Dr. Ananya Rao", Department.GENERAL_MEDICINE, "en-IN", "अनन्या राव", "ଅନନ୍ୟା ରାଓ"),
    ("Dr. Suresh Gowda", Department.GENERAL_MEDICINE, "kn-IN", "सुरेश गौड़ा", "ସୁରେଶ ଗୌଡା"),
    ("Dr. Meera Iyer", Department.PAEDIATRICS, "en-IN", "मीरा अय्यर", "ମୀରା ଆୟାର"),
    ("Dr. Kavita Patnaik", Department.GYNAECOLOGY, "en-IN", "कविता पटनायक", "କବିତା ପଟ୍ଟନାୟକ"),
    ("Dr. Rahul Hegde", Department.ORTHOPAEDICS, "kn-IN", "राहुल हेगड़े", "ରାହୁଲ ହେଗଡେ"),
    ("Dr. Farah Khan", Department.DERMATOLOGY, "en-IN", "फ़राह ख़ान", "ଫରାହ ଖାନ"),
    ("Dr. Vikram Shetty", Department.ENT, "en-IN", "विक्रम शेट्टी", "ବିକ୍ରମ ଶେଟ୍ଟି"),
]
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

    with Session(engine) as session:
        session.add_all(DepartmentRow(name=d.value) for d in Department)
        doctors = [
            Doctor(name=n, department=d.value, language=lang, name_hi=hi, name_od=od)
            for n, d, lang, hi, od in DOCTORS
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
