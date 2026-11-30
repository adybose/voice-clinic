"""Plain English lines for a written prescription, shared by the explanation
session (translator context) and the end-of-visit generator."""

from clinic_api.models import Prescription


def item_line(item: dict) -> str:
    details = [item.get(k, "").strip() for k in ("dose", "timing", "food_relation", "duration")]
    details = [d for d in details if d]
    return f"{item.get('medicine', '').strip()}: {', '.join(details)}" if details else item.get("medicine", "").strip()


def prescription_lines(rx: Prescription | None) -> list[str]:
    if rx is None:
        return []
    lines = [item_line(i) for i in rx.items if i.get("medicine")]
    if rx.advice:
        lines.append(f"Advice: {rx.advice}")
    if rx.follow_up_date:
        lines.append(f"Follow-up visit: {rx.follow_up_date.isoformat()}")
    return lines
