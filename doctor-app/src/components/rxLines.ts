import type { PrescriptionItem } from "../types";

/** "Paracetamol 500 mg: 1 tablet, night, after food, 5 days" (same format as the API). */
export function item_line(item: PrescriptionItem): string {
  const details = [item.dose, item.timing, item.food_relation, item.duration].map((d) => d.trim()).filter(Boolean);
  return details.length ? `${item.medicine.trim()}: ${details.join(", ")}` : item.medicine.trim();
}
