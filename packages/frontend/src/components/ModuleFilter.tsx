import type { Dimension } from "../types";
import { DIMENSION_ORDER } from "../utils";

export type DimensionFilter = Dimension | "all";

interface Props {
  value: DimensionFilter;
  counts: Record<Dimension, number>;
  labels: Record<Dimension, string>;
  onChange: (value: DimensionFilter) => void;
}

export function ModuleFilter({ value, counts, labels, onChange }: Props) {
  const total = DIMENSION_ORDER.reduce((sum, dimension) => sum + counts[dimension], 0);
  const options: { value: DimensionFilter; label: string; count: number }[] = [
    { value: "all", label: "全部模块", count: total },
    ...DIMENSION_ORDER.map((dimension) => ({
      value: dimension,
      label: labels[dimension],
      count: counts[dimension],
    })),
  ];

  return (
    <div className="segmented" role="group" aria-label="按模块筛选">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          className={`segmented-item ${value === option.value ? "segmented-item-active" : ""}`}
          aria-pressed={value === option.value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
          <span className="filter-count">{option.count}</span>
        </button>
      ))}
    </div>
  );
}
