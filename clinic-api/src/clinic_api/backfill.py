"""Bring an existing database up to the current schema without losing bookings.

    uv run python -m clinic_api.backfill

1. Adds missing columns (db.migrate_add_columns).
2. Fills doctor email, mobile, languages and demo password from the seed list.
3. Fills English names, English 'since' / 'medicines' answers, and a clean English
   complaint (earlier versions appended 'Since: … Current medicines: …' to it).
Safe to run more than once: rows that already have the English fields are skipped.
"""

import asyncio
import sys

from sqlmodel import Session, select

from clinic_api import triage
from clinic_api.ai.gemini import GeminiClient
from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_engine, init_db
from clinic_api.english import english_details
from clinic_api.models import Appointment, Doctor, Patient
from clinic_api.seed import DOCTORS, demo_password_hash, doctor_profile


async def backfill(engine, settings: Settings, gemini, sarvam) -> dict[str, int]:
    counts = {"doctors": 0, "patients": 0, "appointments": 0}
    with Session(engine) as session:
        seed = {name: (i, langs) for i, (name, *_rest, langs) in enumerate(DOCTORS)}
        password_hash = None
        for d in session.exec(select(Doctor)).all():
            if d.name not in seed or (d.email and d.password_hash and d.languages and d.gender):
                continue
            i, langs = seed[d.name]
            password_hash = password_hash or demo_password_hash(settings)
            profile = doctor_profile(i, d.name, settings)
            d.email, d.mobile = d.email or profile["email"], d.mobile or profile["mobile"]
            d.languages = d.languages or langs
            d.gender = d.gender or profile["gender"]
            d.password_hash = d.password_hash or password_hash
            session.add(d)
            counts["doctors"] += 1
        session.commit()

        for appt in session.exec(select(Appointment)).all():
            patient = session.get(Patient, appt.patient_id)
            needs_name = patient.name and not patient.name_en
            needs_answers = (appt.since_when and not appt.since_when_en) or (
                appt.current_medicines and not appt.current_medicines_en
            )
            if not (needs_name or needs_answers):
                continue
            english, result = await asyncio.gather(
                english_details(patient.name, appt.since_when, appt.current_medicines, appt.language, gemini, sarvam),
                triage.classify(appt.complaint_original, appt.language, gemini, sarvam),
            )
            if needs_name and english.name_en:
                patient.name_en = english.name_en
                patient.gender = patient.gender or english.gender
                session.add(patient)
                counts["patients"] += 1
            appt.since_when_en = appt.since_when_en or english.since_when_en
            appt.current_medicines_en = appt.current_medicines_en or english.current_medicines_en
            if result.complaint_en:
                appt.complaint_en = result.complaint_en
            session.add(appt)
            session.commit()
            counts["appointments"] += 1

        for patient in session.exec(select(Patient)).all():
            if not patient.name or (patient.name_en and patient.gender):
                continue
            english = await english_details(patient.name, None, None, patient.language, gemini, sarvam)
            changed = False
            if english.name_en and not patient.name_en:
                patient.name_en, changed = english.name_en, True
            if english.gender and not patient.gender:
                patient.gender, changed = english.gender, True
            if changed:
                session.add(patient)
                counts["patients"] += 1
        session.commit()
    return counts


def main() -> None:
    settings = get_settings()
    if not settings.doctor_demo_password:
        sys.exit("DOCTOR_DEMO_PASSWORD is not set in the repo-root .env (see .env.example). Nothing was changed.")
    print(f"Database: {settings.clinic_db_path}")
    init_db()  # creates new tables and adds missing columns
    counts = asyncio.run(backfill(get_engine(), settings, GeminiClient(settings), SarvamClient(settings)))
    for name, n in counts.items():
        print(f"  {name} updated: {n}")
    missing = doctors_without_login(get_engine())
    if missing:
        sys.exit(f"Still without a login: {', '.join(missing)}")
    print("Done. Reload the doctor app; every doctor can log in with DOCTOR_DEMO_PASSWORD.")


def doctors_without_login(engine) -> list[str]:
    with Session(engine) as session:
        return [d.name for d in session.exec(select(Doctor)).all() if not (d.email and d.password_hash)]


if __name__ == "__main__":
    main()
