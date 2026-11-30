import type { Gender } from "../types";

interface Props {
  label: string;
  value: Gender | null;
  onChange: (g: Gender) => void;
  disabled?: boolean;
}

/** Female / Male voice choice for one person's translated words. */
export default function VoiceToggle({ label, value, onChange, disabled }: Props) {
  return (
    <div className="field" role="group" aria-label={label}>
      <span className="label">{label}</span>
      <div className="segmented">
        {(["female", "male"] as Gender[]).map((g) => (
          <button
            key={g}
            type="button"
            className={value === g ? "seg seg-on" : "seg"}
            aria-pressed={value === g}
            disabled={disabled}
            onClick={() => onChange(g)}
          >
            {g === "female" ? "Female" : "Male"}
          </button>
        ))}
      </div>
    </div>
  );
}
