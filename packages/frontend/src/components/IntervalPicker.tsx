import { useEffect, useState } from "react";

const PRESETS = [60, 300, 600, 1800, 3600, 21600, 86400, 604800];

const PRESET_LABELS: Record<number, string> = {
  60: "每分钟",
  300: "每 5 分钟",
  600: "每 10 分钟",
  1800: "每 30 分钟",
  3600: "每小时",
  21600: "每 6 小时",
  86400: "每天",
  604800: "每 7 天",
};

function isPreset(value: number): boolean {
  return PRESETS.includes(value);
}

interface Props {
  id: string;
  value: number;
  onChange: (seconds: number) => void;
  disabled?: boolean;
}

export function IntervalPicker({ id, value, onChange, disabled }: Props) {
  const [custom, setCustom] = useState(() => !isPreset(value));

  useEffect(() => {
    if (isPreset(value)) setCustom(false);
  }, [value]);

  return (
    <div className="interval-picker">
      <select
        id={id}
        value={custom ? "custom" : String(value)}
        onChange={(event) => {
          const next = event.target.value;
          if (next === "custom") {
            setCustom(true);
            return;
          }
          setCustom(false);
          onChange(Number(next));
        }}
        disabled={disabled}
      >
        {PRESETS.map((seconds) => (
          <option key={seconds} value={seconds}>
            {PRESET_LABELS[seconds]}
          </option>
        ))}
        <option value="custom">自定义</option>
      </select>
      {custom ? (
        <div className="interval-custom">
          <input
            id={`${id}-custom`}
            type="number"
            min={60}
            step={60}
            value={value}
            onChange={(event) => onChange(Number(event.target.value))}
            disabled={disabled}
            aria-label="自定义周期（秒）"
          />
          <span className="muted small">秒</span>
        </div>
      ) : null}
    </div>
  );
}
